"""Activation et bascule vers une fenêtre ou une application spécifique."""

from window._common import *  # noqa: F401,F403  (imports partagés + error_handler)
from window.enumeration import obtenir_fenetres_ouvertes
from window.active_app import get_active_application
import json
import re
import threading
import unicodedata

# ---------------------------------------------------------------- lancement par le menu Démarrer
# Une application absente est ouverte par son entrée du menu Démarrer, sans simuler la
# moindre touche. Auparavant son nom était saisi dans la recherche Windows, suivie de
# Entrée : « ouvre le rapport » ouvrait le premier résultat — souvent sur le web.

_DUREE_CACHE_APPS = 600.0       # secondes ; la lecture de la liste dure une à deux secondes
_apps_demarrage = {"liste": None, "heure": 0.0}
_apps_demarrage_verrou = threading.Lock()
# Entrées d'aide, de désinstallation ou de licence : proposées seulement à défaut
_ENTREES_SECONDAIRES = re.compile(r"aide|help|uninstall|desinstall|lisezmoi|readme|licence|license")


def _normaliser_nom(nom):
    """Minuscules, sans accents, espaces ni ponctuation : « Bloc-notes » → « blocnotes »."""
    sans_accents = "".join(c for c in unicodedata.normalize("NFKD", nom) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", sans_accents.lower())


def _applications_demarrage(rafraichir=False):
    """Applications du menu Démarrer : liste de (nom, identifiant), ou [] si la liste est
    indisponible. Le nom demandé n'entre pas dans la commande : la liste entière est lue."""
    with _apps_demarrage_verrou:
        liste, heure = _apps_demarrage["liste"], _apps_demarrage["heure"]
    if liste is not None and not rafraichir and time.monotonic() - heure < _DUREE_CACHE_APPS:
        return liste
    script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
    try:
        resultat = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                                  capture_output=True, timeout=20)
        brut = resultat.stdout.decode("utf-8", errors="replace") if isinstance(resultat.stdout, bytes) else ""
        contenu = json.loads(brut) if brut.strip() else []
        if isinstance(contenu, dict):
            contenu = [contenu]
        liste = [(str(entree["Name"]), str(entree["AppID"])) for entree in contenu
                 if isinstance(entree, dict) and entree.get("Name") and entree.get("AppID")]
    except Exception as e:
        print(f"Liste des applications du menu Démarrer indisponible : {e}")
        return []
    with _apps_demarrage_verrou:
        _apps_demarrage.update(liste=liste, heure=time.monotonic())
    return liste


def _correspondance_demarrage(recherche, applications):
    """L'entrée du menu Démarrer demandée : (nom, identifiant) ou None. Par nom exact, puis
    par début de nom, puis par mots entiers du nom, puis par inclusion (à partir de quatre
    lettres) : « code » désigne Visual Studio Code (son dernier mot), non ZCode."""
    cible = _normaliser_nom(recherche)
    if len(cible) < 2:
        return None
    entrees = [(nom, identifiant, _normaliser_nom(nom), [_normaliser_nom(mot) for mot in nom.split()])
               for nom, identifiant in applications]
    entrees = [entree for entree in entrees if entree[2]]

    def portee(entree):
        _, _, normalise, mots = entree
        if normalise == cible:
            return 0
        if normalise.startswith(cible):
            return 1
        suite = ("".join(mots[i:i + nombre]) == cible
                 for nombre in range(1, len(mots) + 1) for i in range(0, len(mots) - nombre + 1))
        if any(suite):
            return 2
        if len(cible) >= 4 and cible in normalise:
            return 3
        return None

    trouvees = [(portee(entree), entree) for entree in entrees]
    trouvees = [(p, entree) for p, entree in trouvees if p is not None]
    if not trouvees:
        return None
    meilleure = min(p for p, _ in trouvees)
    candidats = [entree for p, entree in trouvees if p == meilleure]
    principaux = [t for t in candidats if not _ENTREES_SECONDAIRES.search(t[2])] or candidats
    nom, identifiant = min(principaux, key=lambda t: len(t[2]))[:2]
    return nom, identifiant


def _ouvrir_application_demarrage(recherches):
    """Ouvre la première application du menu Démarrer qui porte un des noms demandés.
    True si un lancement a été demandé, False si aucune ne correspond."""
    def premiere(liste):
        for nom in recherches:
            entree = _correspondance_demarrage(nom, liste)
            if entree:
                return entree
        return None

    applications = _applications_demarrage()
    entree = premiere(applications)
    if entree is None and applications and time.monotonic() - _apps_demarrage["heure"] > 60:
        entree = premiere(_applications_demarrage(rafraichir=True))
    if entree is None:
        print(f"Aucune application du menu Démarrer ne correspond à « {recherches[0]} »")
        return False
    nom, identifiant = entree
    try:
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{identifiant}"], shell=False)
    except (OSError, subprocess.SubprocessError) as e:
        error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to open app from Start menu: {e}", ErrorSeverity.LOW)
        return False
    print(f"Application « {nom} » ouverte depuis le menu Démarrer")
    return True


def _titre_nomme_l_application(titre, nom_application):
    """Vrai si le titre de la fenêtre est le nom de l'application, ou l'un de ses mots
    entiers (« Calculatrice » ; « Courrier » pour « Courrier et Calendrier »). Par simple
    début de nom, un titre court aurait lancé une autre application."""
    titre, nom = _normaliser_nom(titre), _normaliser_nom(nom_application)
    return titre == nom or titre in [_normaliser_nom(mot) for mot in nom_application.split()]


def _activer_application_uwp(hwnd, titre):
    """Ramène au premier plan la fenêtre « hwnd » d'une application du Store (hébergée par
    ApplicationFrameHost). `explorer.exe shell:AppsFolder\\<identifiant>` active l'instance
    déjà ouverte au lieu d'en lancer une seconde ; son entrée du menu Démarrer est
    retrouvée par le titre de la fenêtre. True si la fenêtre passe au premier plan."""
    import win32gui

    # Titre entier d'abord, puis ses morceaux (« Boîte de réception - Courrier »)
    segments = [titre] + [segment for segment in re.split(r"\s+[-–—]\s+", titre) if len(segment) >= 3]
    entrees = [application for application in _applications_demarrage() if "!" in application[1]]
    for segment in segments:
        entree = _correspondance_demarrage(segment, entrees)
        if entree and _titre_nomme_l_application(segment, entree[0]):
            break
    else:
        print(f"Aucune application du menu Démarrer ne correspond à « {titre} »")
        return False
    nom, identifiant = entree
    try:
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{identifiant}"], shell=False)
    except (OSError, subprocess.SubprocessError) as e:
        error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to activate Store app: {e}", ErrorSeverity.LOW)
        return False
    print(f"Activation de « {nom} » demandée depuis le menu Démarrer")
    for _ in range(12):
        time.sleep(0.25)
        if win32gui.GetForegroundWindow() == hwnd:
            print(f"Fenêtre activée depuis le menu Démarrer ({nom})")
            return True
    return False


def basculer_vers_fenetre(recherche, par_titre=True, par_process=True, exact=False, lancer=True,
                          synonymes=()):
    """Active la fenêtre de « recherche », ou la lance (si « lancer ») par son entrée du
    menu Démarrer. « synonymes » : autres noms acceptés pour l'application à lancer."""
    """
    Bascule vers une fenêtre spécifique en recherchant par titre ou par nom de processus
    
    Args:
        recherche (str): Texte à rechercher dans le titre ou le nom du processus
        par_titre (bool): Rechercher dans le titre de la fenêtre
        par_process (bool): Rechercher dans le nom du processus
        exact (bool): Correspondance exacte ou partielle
        lancer (bool): Si la fenêtre est introuvable, tenter d'ouvrir l'application
        
    Returns:
        bool: True si la fenêtre a été trouvée et activée, False sinon
    """
    os_type = get_os_type()
    recherche_lower = recherche.lower()
    
    # Journalisation pour le débogage
    print(f"Tentative de basculer vers la fenêtre: '{recherche}' (titre: {par_titre}, process: {par_process}, exact: {exact})")
    
    try:
        if os_type == 'windows':
            # Obtenir la liste des fenêtres
            fenetres = obtenir_fenetres_ouvertes()
            
            # Rechercher la fenêtre correspondante
            fenetre_trouvee = None
            
            for fenetre in fenetres:
                match_titre = False
                match_process = False
                trouvee_par_processus = False
                
                if par_titre and fenetre['title']:
                    if exact:
                        match_titre = fenetre['title'].lower() == recherche_lower
                    else:
                        match_titre = recherche_lower in fenetre['title'].lower()
                
                if par_process and fenetre['process_name']:
                    if exact:
                        match_process = fenetre['process_name'] == recherche_lower
                    else:
                        match_process = recherche_lower in fenetre['process_name']
                
                if match_titre or match_process:
                    fenetre_trouvee = fenetre
                    trouvee_par_processus = match_process
                    break
            
            # Si une fenêtre correspondante est trouvée, l'activer
            if fenetre_trouvee:
                hwnd = fenetre_trouvee['hwnd']
                process_name = fenetre_trouvee['process_name'].lower()
                print(f"Fenêtre trouvée: '{fenetre_trouvee['title']}' ({process_name})")
                
                # Importer les modules nécessaires
                import win32gui
                import win32con
                
                # Vérifier si la fenêtre est minimisée
                placement = win32gui.GetWindowPlacement(hwnd)
                if placement[1] == win32con.SW_SHOWMINIMIZED:
                    # Restaurer la fenêtre si elle est minimisée
                    print("Restauration de la fenêtre minimisée")
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                
                # Déjà au premier plan : rien à envoyer. Pour une application demandée par
                # son nom, une autre fenêtre du même processus suffit (sauf pour celles du
                # Store : ApplicationFrameHost les héberge toutes).
                if win32gui.GetForegroundWindow() == hwnd:
                    print("Fenêtre déjà au premier plan")
                    return True
                if trouvee_par_processus and process_name != "applicationframehost" \
                        and get_active_application()[0] == process_name:
                    print("Application déjà au premier plan")
                    return True
                
                # Application du Store : l'activer par son entrée du menu Démarrer, puis
                # passer aux méthodes générales si elle n'est pas au premier plan. L'ancienne
                # « Méthode 0 » envoyait Win+1 à Win+9 : elle ouvrait jusqu'à neuf
                # applications épinglées et annonçait la réussite dès que l'une d'elles
                # avait pour hôte ApplicationFrameHost, comme toutes les applications du Store.
                if process_name == "applicationframehost":
                    if _activer_application_uwp(hwnd, fenetre_trouvee['title']):
                        return True
                
                # Méthode 1: Utiliser SetForegroundWindow directement avec contournement des restrictions
                # Le délai de verrouillage du premier plan et l'attache des threads sont
                # restaurés dans un finally : une erreur de SetForegroundWindow les laissait
                # en place (le délai système restait à 0).
                SPI_GETFOREGROUNDLOCKTIMEOUT = 0x2000
                SPI_SETFOREGROUNDLOCKTIMEOUT = 0x2001
                SPIF_SENDCHANGE = 0x2
                original_timeout = None
                try:
                    print("Tentative avec SetForegroundWindow")
                    # Obtenir le PID du processus
                    pid = fenetre_trouvee['pid']
                    
                    # Contourner les restrictions de sécurité de Windows
                    # Sauvegarder le timeout actuel
                    timeout_buffer = ctypes.c_ulong()
                    ctypes.windll.user32.SystemParametersInfoW(SPI_GETFOREGROUNDLOCKTIMEOUT, 0, 
                                                             ctypes.byref(timeout_buffer), 0)
                    original_timeout = timeout_buffer.value
                    
                    # Définir le timeout à 0 pour permettre le changement immédiat
                    try:
                        ctypes.windll.user32.SystemParametersInfoW(SPI_SETFOREGROUNDLOCKTIMEOUT, 0,
                                                                 ctypes.c_ulong(0), SPIF_SENDCHANGE)
                    except (OSError, AttributeError) as e:
                        error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to set foreground timeout: {e}", ErrorSeverity.LOW)
                    
                    # Autoriser le changement de fenêtre active
                    try:
                        # ASFW_ANY permet à n'importe quelle application de prendre le focus
                        ASFW_ANY = -1
                        ctypes.windll.user32.AllowSetForegroundWindow(ASFW_ANY)
                        # Puis autoriser spécifiquement notre PID cible
                        ctypes.windll.user32.AllowSetForegroundWindow(pid)
                    except (OSError, AttributeError) as e:
                        error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to allow set foreground window: {e}", ErrorSeverity.LOW)
                    
                    # Mettre la fenêtre au premier plan
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                    
                    # Attacher notre thread au thread de la fenêtre cible
                    foreground_thread_id = ctypes.windll.user32.GetWindowThreadProcessId(
                        ctypes.windll.user32.GetForegroundWindow(), None)
                    current_thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
                    
                    if foreground_thread_id != current_thread_id:
                        try:
                            ctypes.windll.user32.AttachThreadInput(current_thread_id, foreground_thread_id, True)
                            attached = True
                        except (OSError, AttributeError) as e:
                            error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to attach thread input: {e}", ErrorSeverity.LOW)
                            attached = False
                    else:
                        attached = False
                    
                    # Essayer SetForegroundWindow, puis détacher notre thread quoi qu'il arrive
                    try:
                        result = win32gui.SetForegroundWindow(hwnd)
                    finally:
                        if attached:
                            try:
                                ctypes.windll.user32.AttachThreadInput(current_thread_id, foreground_thread_id, False)
                            except (OSError, AttributeError) as e:
                                error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to detach thread input: {e}", ErrorSeverity.LOW)
                    
                    time.sleep(0.2)
                    
                    # Vérifier si la fenêtre est maintenant active
                    active_hwnd = win32gui.GetForegroundWindow()
                    if active_hwnd == hwnd:
                        print("Fenêtre activée avec SetForegroundWindow")
                        return True
                except Exception as e:
                    print(f"Erreur SetForegroundWindow: {e}")
                finally:
                    # Restaurer le timeout original
                    if original_timeout is not None:
                        try:
                            ctypes.windll.user32.SystemParametersInfoW(SPI_SETFOREGROUNDLOCKTIMEOUT, 0,
                                                                     ctypes.c_ulong(original_timeout), SPIF_SENDCHANGE)
                        except (OSError, AttributeError) as e:
                            error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to restore foreground timeout: {e}", ErrorSeverity.LOW)
                
                # Méthode 2: Utiliser SwitchToThisWindow
                try:
                    print("Tentative avec SwitchToThisWindow")
                    # Utiliser SwitchToThisWindow pour activer la fenêtre
                    ctypes.windll.user32.SwitchToThisWindow(hwnd, True)
                    time.sleep(0.1)
                    
                    # Vérifier si la fenêtre est maintenant active
                    active_hwnd = win32gui.GetForegroundWindow()
                    if active_hwnd == hwnd:
                        print("Fenêtre activée avec SwitchToThisWindow")
                        return True
                except Exception as e:
                    print(f"Erreur SwitchToThisWindow: {e}")
                
                # Méthode 3: Utiliser BringWindowToTop avec technique avancée
                # L'attache des threads est défaite dans un finally, quoi qu'il arrive.
                attached = False
                try:
                    print("Tentative avec BringWindowToTop et technique avancée")
                    
                    # Définir les constantes
                    ASFW_ANY = -1
                    
                    # Obtenir le thread ID de la fenêtre cible et de notre thread
                    target_thread_id = ctypes.windll.user32.GetWindowThreadProcessId(hwnd, None)
                    current_thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
                    
                    # Attacher notre thread au thread de la fenêtre cible
                    if target_thread_id != current_thread_id:
                        try:
                            attached = ctypes.windll.user32.AttachThreadInput(current_thread_id, target_thread_id, True)
                        except (OSError, AttributeError) as e:
                            error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to attach thread input: {e}", ErrorSeverity.LOW)

                    # Autoriser n'importe quelle fenêtre à devenir active
                    try:
                        ctypes.windll.user32.AllowSetForegroundWindow(ASFW_ANY)
                    except (OSError, AttributeError) as e:
                        error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to allow set foreground: {e}", ErrorSeverity.LOW)
                    
                    # Mettre la fenêtre au premier plan. Le clic de souris qui accompagnait
                    # ces appels est retiré : porté aux coordonnées de la barre de titre de la
                    # cible, il atteignait la fenêtre placée devant elle.
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                    win32gui.BringWindowToTop(hwnd)
                    win32gui.SetForegroundWindow(hwnd)
                except Exception as e:
                    print(f"Erreur BringWindowToTop: {e}")
                finally:
                    # Détacher notre thread si nécessaire
                    if attached:
                        try:
                            ctypes.windll.user32.AttachThreadInput(current_thread_id, target_thread_id, False)
                        except (OSError, AttributeError) as e:
                            error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to detach thread input: {e}", ErrorSeverity.LOW)
                    
                time.sleep(0.2)
                
                # Vérifier si la fenêtre est maintenant active
                active_hwnd = win32gui.GetForegroundWindow()
                if active_hwnd == hwnd:
                    print("Fenêtre activée avec BringWindowToTop et technique avancée")
                    return True
                
                # Méthode 4: Utiliser PostMessage pour envoyer un message d'activation
                try:
                    print("Tentative avec PostMessage")
                    
                    # Envoyer un message WM_SYSCOMMAND avec SC_RESTORE pour restaurer la fenêtre
                    win32gui.PostMessage(hwnd, win32con.WM_SYSCOMMAND, win32con.SC_RESTORE, 0)
                    time.sleep(0.1)
                    
                    # Envoyer un message WM_ACTIVATE pour activer la fenêtre
                    win32gui.PostMessage(hwnd, win32con.WM_ACTIVATE, win32con.WA_ACTIVE, 0)
                    time.sleep(0.1)
                    
                    # Vérifier si la fenêtre est maintenant active
                    active_hwnd = win32gui.GetForegroundWindow()
                    if active_hwnd == hwnd:
                        print("Fenêtre activée avec PostMessage")
                        return True
                except Exception as e:
                    print(f"Erreur PostMessage: {e}")
                
                # Aucun repli par entrée simulée : ils agissent sur la fenêtre au premier
                # plan, pas sur la cible. Un clic aux coordonnées de la barre de titre de la
                # cible atteint la fenêtre placée devant elle ; Alt+Espace ouvre le menu
                # système de la fenêtre au premier plan (et « M » la déplace) ; Alt+Tab passe
                # à la fenêtre précédente, quelle qu'elle soit. L'échec est annoncé tel quel.

                print("Fenêtre trouvée mais impossible de l'activer avec les méthodes directes")
                return False
            
            # Si aucune fenêtre n'est trouvée, essayer d'ouvrir l'application
            # (uniquement si l'utilisateur a demandé à l'ouvrir : « ouvre X »)
            if not lancer:
                print(f"Fenêtre '{recherche}' introuvable, aucune ouverture tentée")
                return False
            print(f"Aucune fenêtre trouvée pour '{recherche}', tentative d'ouverture")
            
            # Méthode 1: Utiliser WScript.Shell.AppActivate
            try:
                print(f"Essai de la méthode WScript.Shell.AppActivate pour {recherche}")
                # Le titre est transmis par variable d'environnement : il ne peut pas
                # fermer la chaîne PowerShell et injecter une commande.
                environnement = os.environ.copy()
                environnement["WHISP_TITRE"] = recherche
                result = subprocess.run(["powershell", "-NoProfile", "-Command",
                                         "(New-Object -ComObject WScript.Shell).AppActivate($env:WHISP_TITRE)"],
                                        capture_output=True, text=True, env=environnement, timeout=15)
                
                # Vérifier si la commande a réussi
                if "True" in result.stdout:
                    print(f"Méthode WScript.Shell.AppActivate réussie pour {recherche}")
                    return True
            except Exception as e:
                print(f"Erreur avec WScript.Shell.AppActivate: {e}")
            
            # Méthode 2 : ouvrir l'application par son entrée du menu Démarrer. Le nom n'est
            # plus saisi dans la recherche Windows, où Entrée ouvrait le premier résultat.
            return _ouvrir_application_demarrage([recherche] + [s for s in synonymes if s])
            
        elif os_type == 'mac':
            # Méthode macOS
            # Le nom passe en argument : il ne peut pas injecter de AppleScript
            script = "on run argv\n tell application (item 1 of argv) to activate\n end run"
            try:
                subprocess.run(["osascript", "-e", script, str(recherche)], capture_output=True, timeout=15)
                return True
            except (subprocess.SubprocessError, FileNotFoundError, OSError) as e:
                error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to activate macOS app: {e}", ErrorSeverity.LOW)
                return False
                
        elif os_type == 'linux':
            # Méthode Linux
            try:
                # Utiliser wmctrl pour activer la fenêtre
                result = subprocess.run(["wmctrl", "-a", recherche], capture_output=True)
                return result.returncode == 0
            except (subprocess.SubprocessError, FileNotFoundError, OSError) as e:
                error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Failed to activate Linux window: {e}", ErrorSeverity.LOW)
                return False
        
        return False
    except Exception as e:
        error_handler.log_error(ErrorCategory.WINDOW_MANAGEMENT, f"Error in basculer_vers_fenetre: {e}", ErrorSeverity.MEDIUM)
        return False

def basculer_vers_application(nom_app):
    """
    Bascule vers une application spécifique si elle est ouverte (fonction de compatibilité)
    Utilise la nouvelle fonction basculer_vers_fenetre
    """
    print(f"Appel de basculer_vers_application avec {nom_app}")
    
    # Utiliser la nouvelle fonction plus robuste
    return basculer_vers_fenetre(nom_app, par_titre=True, par_process=True, exact=False)
