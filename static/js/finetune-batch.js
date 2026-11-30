/**
 * Gestion par lots de la page finetune : sélection multiple et actions groupées
 * (changement de split, sauvegarde des transcriptions, suppression).
 *
 * La sélection existe dans toutes les vues : cases ajoutées aux cartes (grille, liste,
 * compacte) et cases natives du tableau. Les actions appellent les routes
 * /api/finetune/batch_*. La page fournit window.allSamples, window.displaySamples(),
 * window.modifiedSamples, window.groupSamplesByTranscription() et
 * window.retirerEchantillons().
 */

(function () {
    'use strict';

    const etat = {
        modeSelection: false,
        selection: new Set(),
        dernierIndex: -1,
        shiftEnfoncee: false,
        enSynchronisation: false
    };

    const CHAMPS_TRANSCRIPTION = '.transcription-textarea, .transcription-inline-edit';
    const CLES_FICHIERS = ['audio_path', 'text_path', 'json_path'];

    const element = (id) => document.getElementById(id);

    function echantillon(id) {
        return (window.allSamples || []).find(sample => sample.id === id);
    }

    function echantillonsSelectionnes() {
        return Array.from(etat.selection).map(echantillon).filter(Boolean);
    }

    /** Cartes ou lignes du tableau actuellement affichées, dans l'ordre. */
    function elementsAffiches() {
        return Array.from(document.querySelectorAll('.sample-card, tr[id^="sample-row-"]'));
    }

    function idDe(cible) {
        return cible.classList.contains('sample-card')
            ? cible.id.replace('sample-', '')
            : cible.id.replace('sample-row-', '');
    }

    function showNotification(message, type = 'info') {
        if (window.showNotification) {
            window.showNotification(message, type);
            return;
        }
        // Repli : aucun HTML, le message peut provenir du serveur
        console[type === 'danger' ? 'error' : 'log'](message);
    }

    // ------------------------------------------------------------ sélection

    function majBarre() {
        const nombre = etat.selection.size;
        const affiches = elementsAffiches();
        const toutSelectionne = affiches.length > 0 && affiches.every(cible => etat.selection.has(idDe(cible)));

        const compteur = element('selected-count');
        if (compteur) compteur.textContent = nombre;
        const barre = element('bulk-selection-bar');
        if (barre) barre.style.display = etat.modeSelection && nombre > 0 ? 'flex' : 'none';

        const tout = element('select-all-checkbox');
        if (tout) {
            tout.checked = toutSelectionne;
            tout.indeterminate = nombre > 0 && !toutSelectionne;
        }
        const toutTableau = element('table-select-all');
        if (toutTableau) {
            toutTableau.checked = toutSelectionne;
            toutTableau.indeterminate = tout && tout.indeterminate;
        }
    }

    function selectionner(id, choisi, index) {
        if (choisi) {
            etat.selection.add(id);
        } else {
            etat.selection.delete(id);
        }
        if (typeof index === 'number') {
            etat.dernierIndex = index;
        }
        const cible = element(`sample-${id}`) || element(`sample-row-${id}`);
        if (cible) cible.classList.toggle('selected', choisi);
        majBarre();
    }

    function toutSelectionner(choisir) {
        elementsAffiches().forEach((cible, index) => selectionner(idDe(cible), choisir, index));
        if (!choisir) {
            etat.dernierIndex = -1;
        }
    }

    function viderSelection() {
        toutSelectionner(false);
    }

    function selectionnerPlage(debut, fin) {
        const premier = Math.min(debut, fin);
        elementsAffiches().slice(premier, Math.max(debut, fin) + 1)
            .forEach((cible, rang) => selectionner(idDe(cible), true, premier + rang));
    }

    /** Ajoute les cases aux cartes et reflète la sélection sur toutes les vues. */
    function synchroniser() {
        if (!etat.modeSelection || etat.enSynchronisation) return;
        etat.enSynchronisation = true;
        try {
            document.querySelectorAll('.sample-card').forEach((carte, index) => {
                const id = idDe(carte);
                let caseSelection = carte.querySelector('.selection-checkbox input');
                if (!caseSelection) {
                    const conteneur = document.createElement('div');
                    conteneur.className = 'selection-checkbox';
                    conteneur.innerHTML = `
                        <label class="custom-checkbox">
                            <input type="checkbox">
                            <span class="checkmark"></span>
                        </label>
                    `;
                    caseSelection = conteneur.querySelector('input');
                    caseSelection.dataset.sampleId = id;
                    carte.insertBefore(conteneur, carte.firstChild);
                }
                caseSelection.dataset.index = index;
                caseSelection.checked = etat.selection.has(id);
                carte.classList.add('selectable');
                carte.classList.toggle('selected', etat.selection.has(id));
            });
            document.querySelectorAll('.sample-select').forEach((caseSelection) => {
                caseSelection.checked = etat.selection.has(caseSelection.dataset.sampleId);
            });
            majBarre();
        } finally {
            etat.enSynchronisation = false;
        }
    }

    function activerModeSelection(active) {
        etat.modeSelection = active;
        const interrupteur = element('enable-multi-select');
        if (interrupteur) interrupteur.checked = active;
        document.body.classList.toggle('multi-select-mode', active);

        if (active) {
            synchroniser();
            showNotification('Mode sélection multiple activé', 'info');
        } else {
            viderSelection();
            document.querySelectorAll('.selection-checkbox').forEach(conteneur => conteneur.remove());
            document.querySelectorAll('.sample-card').forEach(carte => carte.classList.remove('selectable', 'selected'));
            majBarre();
            showNotification('Mode sélection multiple désactivé', 'info');
        }
    }

    // ------------------------------------------------------------ requêtes

    async function requete(url, corps) {
        let reponse;
        try {
            reponse = await fetch(url, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(corps)
            });
        } catch (erreur) {
            throw new Error('Erreur de connexion au serveur');
        }
        let data;
        try {
            data = await reponse.json();
        } catch (erreur) {
            throw new Error(`Réponse inattendue du serveur (${reponse.status})`);
        }
        if (!data || typeof data.success !== 'boolean') {
            throw new Error('Réponse inattendue du serveur');
        }
        return data;
    }

    /** Indices des échantillons que le serveur n'a pas pu traiter. */
    function indicesEnEchec(data) {
        return new Set((data.errors || []).map(erreur => erreur.index));
    }

    /** Notification de fin de lot : succès, ou détail des échecs (un lot n'est pas annulé
     *  parce que certains échantillons ont échoué : les autres restent traités). */
    function annoncer(data, messageSucces, titreEchec) {
        const erreurs = data.errors || [];
        if (!erreurs.length) {
            showNotification(messageSucces, 'success');
            return;
        }
        const detail = erreurs.slice(0, 3).map(erreur => erreur.error).join(' ; ');
        const suite = erreurs.length > 3 ? '…' : '';
        const traites = data.done ? `${data.done} traité(s), ` : '';
        showNotification(`${titreEchec} : ${traites}${erreurs.length} en échec — ${detail}${suite}`, 'danger');
    }

    function gererErreur(erreur) {
        showNotification(erreur.message, 'danger');
    }

    // ------------------------------------------------------------ actions

    function changerSplitParLot(split, samples = echantillonsSelectionnes()) {
        const aDeplacer = samples.filter(sample => sample.split !== split);
        if (!aDeplacer.length) {
            if (samples.length) showNotification(`Les échantillons sélectionnés sont déjà dans « ${split} »`, 'info');
            return Promise.resolve(null);
        }
        return requete('/api/finetune/batch_change_split', {
            updates: aDeplacer.map(sample => ({
                audio_path: sample.audio_path,
                text_path: sample.text_path,
                json_path: sample.json_path,
                split
            }))
        }).then((data) => {
            const echecs = indicesEnEchec(data);
            // Les nouveaux chemins suivent le rangement du serveur : records/<moteur>/<split>/<fichier>
            aDeplacer.forEach((sample, index) => {
                if (echecs.has(index)) return;
                sample.split = split;
                CLES_FICHIERS.forEach((cle) => {
                    sample[cle] = `records/${sample.engine}/${split}/${sample[cle].split('/').pop()}`;
                });
            });
            if (window.displaySamples) window.displaySamples();
            viderSelection();
            annoncer(data, `${data.done} échantillon(s) déplacé(s) vers « ${split} »`, 'Déplacement incomplet');
            return data;
        });
    }

    function modificationsEnAttente(seulementSelection) {
        const updates = [];
        document.querySelectorAll(`${CHAMPS_TRANSCRIPTION}.modified`).forEach((champ) => {
            const sampleId = champ.dataset.sampleId;
            if (seulementSelection && !etat.selection.has(sampleId)) return;
            updates.push({
                sampleId,
                text_path: champ.dataset.textPath,
                json_path: champ.dataset.jsonPath,
                transcription: champ.value.trim()
            });
        });
        return updates;
    }

    function sauvegarder(updates) {
        return requete('/api/finetune/batch_update', {
            updates: updates.map(({ sampleId, ...chemins }) => chemins)
        }).then((data) => {
            const echecs = indicesEnEchec(data);
            updates.forEach((update, index) => {
                if (echecs.has(index)) return;
                const champ = document.querySelector(`${CHAMPS_TRANSCRIPTION}[data-text-path="${update.text_path}"]`);
                if (champ) {
                    champ.classList.remove('modified');
                    champ.setAttribute('data-original', update.transcription);
                }
                if (window.modifiedSamples) window.modifiedSamples.delete(update.sampleId);
                const sample = echantillon(update.sampleId);
                if (sample) sample.transcription = update.transcription;
            });
            // La transcription conditionne le regroupement par doublons
            if (window.groupSamplesByTranscription) window.groupSamplesByTranscription();
            return data;
        });
    }

    function sauvegarderTout() {
        const updates = modificationsEnAttente(false);
        if (!updates.length) {
            showNotification('Aucune modification à sauvegarder', 'info');
            return Promise.resolve(null);
        }
        return sauvegarder(updates)
            .then(data => annoncer(data, `${data.done} transcription(s) sauvegardée(s)`, 'Sauvegarde incomplète'));
    }

    function supprimerParLot(samples = echantillonsSelectionnes()) {
        if (!samples.length) return Promise.resolve(null);
        const message = `Supprimer ${samples.length} échantillon(s) ? Les fichiers audio et transcriptions seront définitivement supprimés.`;
        if (!confirm(message)) return Promise.resolve(null);

        return requete('/api/finetune/batch_delete', {
            samples: samples.map(sample => ({
                audio_path: sample.audio_path,
                text_path: sample.text_path,
                json_path: sample.json_path
            }))
        }).then((data) => {
            const echecs = indicesEnEchec(data);
            const supprimes = samples.filter((sample, index) => !echecs.has(index)).map(sample => sample.id);
            viderSelection();
            if (window.retirerEchantillons) window.retirerEchantillons(supprimes);
            annoncer(data, `${supprimes.length} échantillon(s) supprimé(s)`, 'Suppression incomplète');
            return data;
        });
    }

    // ------------------------------------------------------------ interface

    function ecouter(id, evenement, gestionnaire) {
        const cible = element(id);
        if (cible) cible.addEventListener(evenement, gestionnaire);
    }

    function raccourcisClavier() {
        document.addEventListener('keydown', (e) => {
            // Ctrl+S sauvegarde tout, y compris depuis un champ (et remplace
            // « Enregistrer la page » du navigateur)
            if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 's') {
                e.preventDefault();
                sauvegarderTout().catch(gererErreur);
                return;
            }
            if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName) || document.querySelector('.modal.show')) return;

            if (e.key === 'm' || e.key === 'M') {
                e.preventDefault();
                activerModeSelection(!etat.modeSelection);
                return;
            }
            if (!etat.modeSelection) return;

            if (e.ctrlKey && e.key.toLowerCase() === 'a') {
                e.preventDefault();
                toutSelectionner(true);
            } else if (e.ctrlKey && e.key.toLowerCase() === 'd') {
                e.preventDefault();
                viderSelection();
            } else if (e.key === 'Delete' && etat.selection.size > 0) {
                e.preventDefault();
                supprimerParLot().catch(gererErreur);
            } else if (['1', '2', '3'].includes(e.key) && etat.selection.size > 0) {
                e.preventDefault();
                changerSplitParLot({ 1: 'train', 2: 'validation', 3: 'test' }[e.key]).catch(gererErreur);
            }
        });

        document.addEventListener('keyup', (e) => {
            if (e.key === 'Shift') etat.shiftEnfoncee = false;
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Shift') etat.shiftEnfoncee = true;
        });
    }

    function ecouterConteneur() {
        const conteneur = element('samples-container');
        if (!conteneur) return;

        // Délégation : les cartes et les lignes sont recréées à chaque affichage
        conteneur.addEventListener('change', (e) => {
            if (!e.target.matches('.selection-checkbox input, .sample-select')) return;
            selectionner(e.target.dataset.sampleId, e.target.checked, parseInt(e.target.dataset.index, 10));
        });

        conteneur.addEventListener('click', (e) => {
            if (!etat.modeSelection) return;
            if (e.target.closest('button, audio, textarea, input, select, label, a')) return;
            const cible = e.target.closest('.sample-card, tr[id^="sample-row-"]');
            if (!cible) return;
            e.preventDefault();
            const index = elementsAffiches().indexOf(cible);
            if (etat.shiftEnfoncee && etat.dernierIndex !== -1) {
                selectionnerPlage(etat.dernierIndex, index);
            } else {
                selectionner(idDe(cible), !etat.selection.has(idDe(cible)), index);
            }
        });

        // L'affichage est refait après chaque action : les cases suivent
        new MutationObserver(synchroniser).observe(conteneur, { childList: true, subtree: true });
    }

    function init() {
        ecouter('enable-multi-select', 'change', (e) => activerModeSelection(e.target.checked));
        ecouter('select-all-checkbox', 'change', (e) => toutSelectionner(e.target.checked));
        ecouter('clear-selection', 'click', viderSelection);
        ecouter('bulk-set-train', 'click', () => changerSplitParLot('train').catch(gererErreur));
        ecouter('bulk-set-validation', 'click', () => changerSplitParLot('validation').catch(gererErreur));
        ecouter('bulk-set-test', 'click', () => changerSplitParLot('test').catch(gererErreur));
        ecouter('bulk-save', 'click', () => {
            const updates = modificationsEnAttente(true);
            if (!updates.length) {
                showNotification('Aucune modification à sauvegarder dans la sélection', 'info');
                return;
            }
            sauvegarder(updates)
                .then(data => annoncer(data, `${data.done} transcription(s) sauvegardée(s)`, 'Sauvegarde incomplète'))
                .catch(gererErreur);
        });
        ecouter('bulk-delete', 'click', () => supprimerParLot().catch(gererErreur));
        ecouterConteneur();
        raccourcisClavier();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

    // Interface mise à la disposition de la page (unifier le split d'un groupe…)
    window.batchModule = {
        get modeSelection() { return etat.modeSelection; },
        get selectedSamples() { return etat.selection; },
        activerModeSelection,
        toutSelectionner,
        viderSelection,
        changerSplitParLot,
        supprimerParLot,
        sauvegarderTout
    };
})();
