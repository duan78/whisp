## Plan — Refactor des fichiers monolithiques

### Principe directeur
**Minimiser le risque de régression.** Les 39 tests ne couvrent ni `speech_recognition_module`, ni `tts_module`, ni `window_manager`. Il n'y a pas de filet de sécurité automatique, donc chaque extraction doit préserver la compatibilité par un **shim de ré-export** (le pattern déjà utilisé pour `config.py`/`core/` dans ce projet).

Le découpage suit un ordre de **risque croissant** : on commence par le plus sûr.

---

### 1. `window_manager.py` (1862 lignes → ~250 + 5 modules) — RISQUE FAIBLE

C'est le candidat idéal : quasi-stateless (1 seul global `error_handler`), fonctions quasi-pures (inputs → appels OS → retour). 4 appelants externes seulement.

**Découpage** (chacun garde un import de `error_handler`) :
- `window/commands.py` — `executer_commande_fenetre` (le dispatcher géant, 520 lignes)
- `window/monitors.py` — `get_monitor_count`, `deplacer_fenetre_vers_ecran`
- `window/focus.py` — `basculer_vers_fenetre`, `basculer_vers_application`
- `window/enumeration.py` — `obtenir_fenetres_ouvertes`, `obtenir_applications_ouvertes`
- `window/active_app.py` — `get_active_application`, `is_browser_active`, `get_active_browser`, `get_active_browser_tab_info`, `detect_application_context`
- `window_manager.py` (shim) — re-exporte les 6 noms de l'API publique pour préserver `from window_manager import ...`

**Validation** : import des 4 appelants (`command_processor`, `accessibility_commands`, `browser_commands`, `keyboard_commands`) + smoke test de chaque fonction publique.

---

### 2. `speech_recognition_module.py` (5071 lignes) — EXTRACTION CIBLÉE, RISQUE MODÉRÉ

Un découpage complet en 16 modules est trop risqué (55 globals mutés via `global`, threads d'écoute qui référencent l'état des engines, dépendances circulaires probables). On extrait **uniquement les clusters les plus indépendants** qui n'ont pas de couplage d'état problématique :

- **`stt/finetune.py`** (lignes 3399-3819, ~420 lignes) — `save_audio_for_fine_tuning`, `normalize_text`, `generate_huggingface_dataset`, `split_dataset`. Très indépendant (appelé par web_interface et finetune_api, ne touche pas aux globals d'engine).
- **`stt/metrics.py`** (lignes 1606-2043, ~430 lignes) — `WhisperCache`, `whisper_cache`, `stt_metrics`, `get_stt_metrics`, `reset_stt_metrics`, `update_stt_metrics`. État isolé (un dict `stt_metrics` + un singleton cache).

`speech_recognition_module.py` garde tout le reste (bootstrap, engines, listening, runtime) et importe depuis les nouveaux modules pour préserver la compatibilité. Réduction nette : ~850 lignes.

**Ce qu'on ne fait PAS maintenant** : découper les engines/listening/runtime en modules séparés. Cela exigerait de refactorer les 55 globals en un objet d'état partagé — un travail profond qui mérite son propre chantier avec tests dédiés.

---

### 3. `tts_module.py` (2109 lignes) — EXTRACTION CIBLÉE, RISQUE MODÉRÉ

Même approche prudente. Couplage d'état élevé (28 globals). On extrait le cluster le plus isolé :

- **`tts/coqui.py`** (lignes 109-282, ~173 lignes) — `COQUI_MODELS`, `DEFAULT_COQUI_MODEL_ID`, `get_coqui_models`, `get_current_coqui_model`, `get_coqui_model_description`, `load_coqui_model`, `load_coqui_model_fallback`. Ce cluster gère ses propres globals (`coqui_model`, `coqui_available`, etc.) de façon relativement autonome.

`tts_module.py` garde le reste et réimporte depuis `tts/coqui.py`. Réduction nette : ~170 lignes.

**Ce qu'on ne fait PAS maintenant** : le découpage complet (readers par engine, lifecycle, control) exigerait de centraliser les 28 globals dans un état partagé.

---

### 4. `web_interface.py` (2715 lignes) — BLUEPRINTS FLASK, RISQUE MODÉRÉ

L'idiome Flask standard pour découper une grosse app : les **Blueprints**. Les routes sont déjà groupées naturellement (cf. l'inventaire de 57 routes du plan sécurité). On extrait les groupes les plus volumineux et cohérents :

- **`web/blueprints/finetune.py`** — les routes `/api/finetune/*` (samples, batch_update, regenerate_dataset, etc. — ~6 routes, ~400 lignes)
- **`web/blueprints/bugs.py`** — les routes `/api/bug_tickets/*` (CRUD + comments — ~5 routes, ~200 lignes)
- **`web/blueprints/shortcuts.py`** — les routes custom shortcuts (`/add`, `/update`, `/delete`, `/get` — ~4 routes)
- **`web/blueprints/aliases.py`** — les routes command aliases (`/add`, `/remove`, `/reload`, `/get` — ~4 routes)

`web_interface.py` crée l'app, enregistre les blueprints, et garde les routes cœur (`/status`, `/events` SSE, `/toggle`, `/set_api_key`, etc.).

**Validation** : vérifier que les 54 routes sont toujours enregistrées après refactor (`len(app.url_map.iter_rules())`).

---

### Pattern de compatibilité (pour tous les fichiers)

Chaque fichier original reste présent et agit comme un **shim** :
```python
# speech_recognition_module.py (shim)
from stt.finetune import save_audio_for_fine_tuning, generate_huggingface_dataset, ...
from stt.metrics import get_stt_metrics, reset_stt_metrics, ...
# + tout le code qui n'a pas été extrait reste ici
```
→ Les `from speech_recognition_module import X` existants continuent de fonctionner sans modification des appelants.

### Validation à chaque étape
- `python -m py_compile` sur tous les fichiers touchés
- `python -c "import main"` (smoke test de la chaîne d'imports complète)
- `python -m pytest tests/` (les 39 tests doivent rester verts)
- Pour window_manager : test d'import des 4 appelants
- Pour web_interface : vérification du compte de routes
- À la fin : `git commit` par étape pour pouvoir bisect en cas de régression

### Honnêteté sur les limites
Ce plan fait une **réduction ciblée et sûre**, pas un découpage architectural complet. Les fichiers STT et TTS resteront larges car leur état global partagé empêche un découpage aveugle. Un refactoring plus profond (centralisation de l'état dans des classes `STTRuntime`/`TTSState`) est un chantier ultérieur qui nécessitera d'abord d'écrire des tests couvrant ces modules.