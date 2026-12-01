/**
 * Raccourcis clavier pour l'accessibilité
 * @module AccessibilityShortcuts
 */

class AccessibilityShortcuts {
  constructor() {
    this.shortcuts = {
      'Alt+Shift+M': 'toggleMicrophone',
      'Alt+Shift+H': 'showHelp',
      'Alt+Shift+C': 'focusChat',
      'Alt+Shift+S': 'focusSearch',
      'Alt+Shift+T': 'toggleTheme',
      'Escape': 'closeModals'
    };

    this.init();
  }

  init() {
    document.addEventListener('keydown', (e) => this.handleKeyPress(e));
  }

  handleKeyPress(e) {
    const key = this.getKeyString(e);
    const action = this.shortcuts[key];
    if (!action) return;
    // Seuls les raccourcis composés (Alt+Maj+…) sont captés : Échap garde aussi son effet
    // natif (fermer une liste déroulante, effacer un champ de recherche…)
    if (key !== 'Escape') e.preventDefault();
    this[action]();
  }

  getKeyString(e) {
    const parts = [];
    if (e.altKey) parts.push('Alt');
    if (e.shiftKey) parts.push('Shift');
    if (e.ctrlKey) parts.push('Ctrl');
    if (e.metaKey) parts.push('Meta');
    parts.push(e.key);

    return parts.join('+');
  }

  toggleMicrophone() {
    const toggleBtn = document.getElementById('toggle-button');
    if (toggleBtn) {
      toggleBtn.click();
      const isPressed = toggleBtn.getAttribute('aria-pressed') === 'true';
      this.announce(`Microphone ${isPressed ? 'activé' : 'désactivé'}`);
    }
  }

  showHelp() {
    const helpBtn = document.getElementById('help-button');
    if (helpBtn) {
      helpBtn.click();
    }
  }

  // La conversation (saisie, recherche) vit dans un onglet masqué tant qu'il n'est pas
  // actif : on ouvre l'onglet avant de donner le focus, et on n'annonce « activée » que si
  // le champ est réellement visible. Retourne la zone de saisie si elle est visible.
  ouvrirConversation() {
    const saisie = document.getElementById('text-command-input');
    if (!saisie) return null;
    if (!saisie.getClientRects().length) {
      const onglet = document.querySelector('.tab-button[data-tab="conversation"]');
      if (onglet) onglet.click();
    }
    return saisie.getClientRects().length ? saisie : null;
  }

  focusChat() {
    const saisie = this.ouvrirConversation();
    if (!saisie) {
      this.announce('Zone de saisie de conversation non disponible');
      return;
    }
    saisie.focus();
    this.announce('Zone de saisie de conversation activée');
  }

  focusSearch() {
    const saisie = this.ouvrirConversation();
    const recherche = document.getElementById('chat-search-input');
    if (!saisie || !recherche) {
      this.announce('Recherche non disponible');
      return;
    }

    // La barre de recherche est repliée par défaut
    const barre = document.getElementById('chat-search-bar');
    if (barre && barre.classList.contains('hidden')) {
      const bouton = document.getElementById('search-chat');
      if (bouton) bouton.click();
    }
    if (!recherche.getClientRects().length) {
      this.announce('Recherche non disponible');
      return;
    }
    recherche.focus();
    this.announce('Barre de recherche activée');
  }

  toggleTheme() {
    // Même fonction que le bouton du pied de page (components/theme-toggle.html) :
    // basculer ici de son côté laissait l'icône et la classe en désaccord.
    if (typeof window.basculerTheme === 'function') {
      window.basculerTheme();
      this.announce(document.documentElement.classList.contains('dark-mode') ? 'Mode sombre activé' : 'Mode clair activé');
    } else {
      this.announce('Changement de thème non disponible');
    }
  }

  closeModals() {
    // Fenêtres réellement ouvertes : classe « active » ou affichage en style inline
    // (l'aide rapide de la page d'accueil). On passe par son bouton de fermeture quand
    // il existe, pour que la page rende le focus comme après un clic.
    let fermees = 0;

    document.querySelectorAll('.modal').forEach((modale) => {
      const ouverte = modale.classList.contains('active') ||
                      (modale.style.display && modale.style.display !== 'none');
      if (!ouverte) return;

      const boutonFermer = modale.querySelector('.close');
      if (boutonFermer) {
        boutonFermer.click();
      } else {
        modale.classList.remove('active');
        modale.style.display = 'none';
      }
      fermees++;
    });

    if (fermees > 0) {
      this.announce(`${fermees} fenêtre(s) fermée(s)`);
    }
  }

  announce(message) {
    const announcement = document.getElementById('announcements');
    if (announcement) {
      announcement.textContent = message;
      // Clear after announcement to allow repeat announcements
      setTimeout(() => {
        announcement.textContent = '';
      }, 1000);
    } else {
      // Fallback: create temporary announcement region
      const tempAnnouncement = document.createElement('div');
      tempAnnouncement.setAttribute('aria-live', 'polite');
      tempAnnouncement.setAttribute('aria-atomic', 'true');
      tempAnnouncement.className = 'sr-only';
      tempAnnouncement.style.position = 'absolute';
      tempAnnouncement.style.left = '-10000px';
      tempAnnouncement.style.width = '1px';
      tempAnnouncement.style.height = '1px';
      tempAnnouncement.textContent = message;

      document.body.appendChild(tempAnnouncement);
      setTimeout(() => {
        tempAnnouncement.remove();
      }, 1000);
    }
  }
}

// Initialisation
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => {
    if (!window.accessibilityShortcuts) {
      window.accessibilityShortcuts = new AccessibilityShortcuts();
    }
  });
} else {
  if (!window.accessibilityShortcuts) {
    window.accessibilityShortcuts = new AccessibilityShortcuts();
  }
}

// Export
if (typeof module !== 'undefined' && module.exports) {
  module.exports = AccessibilityShortcuts;
}
