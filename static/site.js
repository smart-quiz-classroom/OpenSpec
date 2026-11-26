(() => {
  'use strict';

  const shell = document.querySelector('.site-shell');
  const sidebarToggle = document.getElementById('sidebar-toggle');
  if (shell && sidebarToggle) {
    const storageKey = 'smart-quiz-sidebar-collapsed';
    const setCollapsed = collapsed => {
      shell.classList.toggle('sidebar-collapsed', collapsed);
      sidebarToggle.setAttribute('aria-expanded', String(!collapsed));
      sidebarToggle.setAttribute('aria-label', collapsed ? '展開側邊導覽' : '收合側邊導覽');
    };
    setCollapsed(localStorage.getItem(storageKey) === 'true');
    sidebarToggle.addEventListener('click', () => {
      const collapsed = !shell.classList.contains('sidebar-collapsed');
      setCollapsed(collapsed);
      localStorage.setItem(storageKey, String(collapsed));
    });
  }

  document.querySelectorAll('.toast').forEach(toast => {
    window.setTimeout(() => toast.remove(), 3000);
  });

  const modalBackdrop = document.querySelector('.import-modal-backdrop');
  if (modalBackdrop) {
    const dialog = modalBackdrop.querySelector('[role="dialog"]');
    if (shell) {
      document.body.append(modalBackdrop);
      shell.inert = true;
    }

    const focusable = () => Array.from(dialog.querySelectorAll(
      'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
    ));
    const initialFocus = dialog.querySelector('[autofocus]') || focusable()[0] || dialog;
    initialFocus.focus();
    dialog.addEventListener('keydown', event => {
      if (event.key !== 'Tab') return;
      const controls = focusable();
      if (!controls.length) {
        event.preventDefault();
        dialog.focus();
        return;
      }
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
        event.preventDefault();
        first.focus();
      }
    });
  }
})();
