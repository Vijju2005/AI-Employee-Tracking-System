// EBT System — Enterprise Platform main.js

// ── Initialize Lucide Icons ────────────────────────────────
function initLucideIcons() {
  if (typeof lucide !== 'undefined' && lucide.createIcons) {
    lucide.createIcons();
  }
}
document.addEventListener('DOMContentLoaded', initLucideIcons);

// ── Sidebar toggle (mobile) ────────────────────────────────
const sidebar   = document.getElementById('sidebar');
const overlay   = document.getElementById('sidebarOverlay');
const hamburger = document.getElementById('hamburger');

function openSidebar()  { sidebar?.classList.add('open');    overlay?.classList.add('active'); }
function closeSidebar() { sidebar?.classList.remove('open'); overlay?.classList.remove('active'); }

hamburger?.addEventListener('click', openSidebar);
overlay?.addEventListener('click', closeSidebar);

// ── Flash message auto-dismiss ─────────────────────────────
document.querySelectorAll('.flash-msg').forEach(msg => {
  const close = msg.querySelector('.close-flash');
  close?.addEventListener('click', () => msg.remove());
  setTimeout(() => msg?.remove(), 6000);
});

// ── Global Confirm Dialogs (data-confirm) ──────────────────
document.querySelectorAll('[data-confirm]').forEach(el => {
  el.addEventListener('click', e => {
    if (!confirm(el.dataset.confirm)) e.preventDefault();
  });
});

// ── EBT System Confirm Modal (data-confirm-modal) ─────────────
function hrmsConfirm({ title = 'Confirm Action', message = 'Are you sure?', type = 'danger', onConfirm }) {
  const overlay = document.createElement('div');
  overlay.className = 'confirm-modal-overlay';
  overlay.innerHTML = `
    <div class="confirm-modal" role="dialog" aria-modal="true" aria-labelledby="cmTitle">
      <div class="confirm-modal-header">
        <div class="confirm-modal-icon ${type}">
          <i data-lucide="${type === 'danger' ? 'trash-2' : 'alert-triangle'}"></i>
        </div>
        <h3 class="confirm-modal-title" id="cmTitle">${title}</h3>
      </div>
      <div class="confirm-modal-body">${message}</div>
      <div class="confirm-modal-footer">
        <button class="btn btn-secondary btn-sm" id="cmCancel">Cancel</button>
        <button class="btn ${type === 'danger' ? 'btn-danger' : 'btn-primary'} btn-sm" id="cmConfirm">Confirm</button>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  if (typeof lucide !== 'undefined') lucide.createIcons();

  const close = () => overlay.remove();
  overlay.querySelector('#cmCancel').addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
  overlay.querySelector('#cmConfirm').addEventListener('click', () => {
    close();
    if (typeof onConfirm === 'function') onConfirm();
  });
}

// ── Toast Utility ──────────────────────────────────────────
function hrmsToast(message, type = 'info', duration = 4000) {
  let stack = document.getElementById('toastStack');
  if (!stack) {
    stack = document.createElement('div');
    stack.className = 'toast-stack';
    stack.id = 'toastStack';
    document.body.appendChild(stack);
  }
  const iconMap = { success: 'check-circle-2', error: 'x-circle', info: 'info', warning: 'alert-triangle' };
  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.innerHTML = `<i data-lucide="${iconMap[type] || 'info'}"></i><span>${message}</span>`;
  stack.appendChild(toast);
  if (typeof lucide !== 'undefined') lucide.createIcons();
  toast.addEventListener('click', () => toast.remove());
  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(8px)';
    toast.style.transition = 'all 0.25s ease';
    setTimeout(() => toast.remove(), 260);
  }, duration);
}

// ── Active nav item detection ──────────────────────────────
(function() {
  const path = window.location.pathname;
  let bestMatch = null;
  let maxLen = -1;

  document.querySelectorAll('.nav-item').forEach(item => {
    const href = item.getAttribute('href');
    if (!href) return;
    const cleanHref = href.split('?')[0];

    if (href === path || href === window.location.pathname + window.location.search) {
      bestMatch = item; maxLen = 99999;
    } else if (cleanHref !== '/' && (path === cleanHref || path.startsWith(cleanHref + '/'))) {
      if (cleanHref.length > maxLen) { bestMatch = item; maxLen = cleanHref.length; }
    } else if (cleanHref === '/' && path === '/' && maxLen < 0) {
      bestMatch = item; maxLen = 0;
    }
  });

  if (bestMatch) {
    document.querySelectorAll('.nav-item.active').forEach(el => el.classList.remove('active'));
    bestMatch.classList.add('active');
  }

  // Close sidebar on mobile nav click
  document.querySelectorAll('.nav-item').forEach(link => {
    link.addEventListener('click', () => {
      if (window.innerWidth <= 768) closeSidebar();
    });
  });
})();

// ── Topbar live clock ──────────────────────────────────────
const clockEl = document.getElementById('liveClock');
if (clockEl) {
  function updateClock() {
    clockEl.textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }
  updateClock();
  setInterval(updateClock, 1000);
}

// ── Notification Dropdown ──────────────────────────────────
(function() {
  const container = document.getElementById('notifContainer');
  const btn  = document.getElementById('notifBtn');
  const drop = document.getElementById('notifDropdown');
  const listEl = document.getElementById('notifDropdownList');
  const badgeEl = document.getElementById('notifUnreadBadge');
  const markAllBtn = document.getElementById('notifMarkAllBtn');
  if (!btn || !drop || !container) return;

  const listUrl = container.dataset.listUrl || '/notifications/api/list';
  const readAllUrl = container.dataset.readAllUrl || '/notifications/read-all';
  const csrfToken = container.dataset.csrf || '';

  function updateBadge(count) {
    if (!badgeEl) return;
    const n = parseInt(count || 0, 10);
    badgeEl.textContent = String(n);
    badgeEl.style.display = n > 0 ? 'inline-block' : 'none';
  }

  function escapeNotifHtml(val) {
    return String(val || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  function loadNotifications() {
    if (!listEl) return;
    fetch(listUrl, { credentials: 'same-origin' })
      .then(r => r.json())
      .then(data => {
        updateBadge(data.unread_count);
        const items = data.items || [];
        if (items.length === 0) {
          listEl.innerHTML = '<div style="padding:1.4rem;text-align:center;font-size:0.82rem;color:#64748B;">No notifications yet</div>';
          return;
        }
        listEl.innerHTML = items.map(n => `
          <div class="notif-item" data-id="${n.id}" data-link="${escapeNotifHtml(n.link_url || '')}"
               style="padding:0.75rem 1rem;border-bottom:1px solid #F1F5F9;cursor:pointer;background:${n.is_read ? '#FFFFFF' : '#F0F9FF'};">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:0.4rem;">
              <strong style="font-size:0.83rem;color:#0F172A;">${escapeNotifHtml(n.title)}</strong>
              ${n.is_read ? '' : '<span style="width:7px;height:7px;border-radius:50%;background:#2563EB;flex-shrink:0;"></span>'}
            </div>
            <div style="font-size:0.78rem;color:#475569;margin-top:0.2rem;">${escapeNotifHtml(n.message)}</div>
            <div style="font-size:0.7rem;color:#94A3B8;margin-top:0.25rem;">${escapeNotifHtml(n.created_at)}</div>
          </div>
        `).join('');

        listEl.querySelectorAll('.notif-item').forEach(el => {
          el.addEventListener('click', () => {
            const nid = el.dataset.id;
            const link = el.dataset.link;
            fetch(`/notifications/${nid}/read`, {
              method: 'POST',
              credentials: 'same-origin',
              headers: { 'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': csrfToken }
            }).then(r => r.json()).then(res => {
              updateBadge(res.unread_count);
              if (link) window.location.href = link;
              else loadNotifications();
            }).catch(() => { if (link) window.location.href = link; });
          });
        });
      })
      .catch(() => {
        listEl.innerHTML = '<div style="padding:1.25rem;text-align:center;font-size:0.82rem;color:#64748B;">Unable to load notifications</div>';
      });
  }

  if (markAllBtn) {
    markAllBtn.addEventListener('click', e => {
      e.stopPropagation();
      fetch(readAllUrl, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': csrfToken }
      }).then(r => r.json()).then(res => {
        updateBadge(res.unread_count);
        loadNotifications();
      });
    });
  }

  btn.addEventListener('click', e => {
    e.stopPropagation();
    const open = drop.style.display !== 'none';
    const pd = document.getElementById('profileDropdown');
    if (pd) pd.style.display = 'none';
    drop.style.display = open ? 'none' : 'block';
    if (!open) loadNotifications();
  });
  document.addEventListener('click', e => {
    if (!btn.contains(e.target) && !drop.contains(e.target)) drop.style.display = 'none';
  });
})();

// ── Profile Dropdown ───────────────────────────────────────
(function() {
  const btn  = document.getElementById('profileBtn');
  const drop = document.getElementById('profileDropdown');
  if (!btn || !drop) return;

  btn.addEventListener('click', e => {
    e.stopPropagation();
    const open = drop.style.display !== 'none';
    // close notif first
    const nd = document.getElementById('notifDropdown');
    if (nd) nd.style.display = 'none';
    drop.style.display = open ? 'none' : 'block';
  });
  document.addEventListener('click', e => {
    if (!btn.contains(e.target) && !drop.contains(e.target)) drop.style.display = 'none';
  });
})();

// ── Global Search Ctrl+K ───────────────────────────────────
document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
    e.preventDefault();
    const inp = document.getElementById('searchInput');
    if (inp) { inp.focus(); inp.select(); }
  }
  if (e.key === 'Escape') {
    const inp = document.getElementById('searchInput');
    if (inp && document.activeElement === inp) inp.blur();
    // Close all dropdowns
    ['notifDropdown','profileDropdown'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.style.display = 'none';
    });
  }
});

// ── Form submit loading state ──────────────────────────────
document.querySelectorAll('form[data-loading]').forEach(form => {
  form.addEventListener('submit', e => {
    const submitter = e.submitter;
    if (submitter && submitter.name && submitter.value) {
      if (!form.querySelector(`input[type="hidden"][name="${submitter.name}"]`)) {
        const hidden = document.createElement('input');
        hidden.type = 'hidden';
        hidden.name = submitter.name;
        hidden.value = submitter.value;
        form.appendChild(hidden);
      }
    }
    const btn = submitter || form.querySelector('button[type="submit"]');
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner"></span> Processing...';
    }
  });
});

// ── Sidebar Collapsible Groups ─────────────────────────────
document.querySelectorAll('.sidebar-group-toggle').forEach(toggle => {
  toggle.addEventListener('click', () => {
    const group = toggle.closest('.sidebar-group');
    group?.classList.toggle('open');
  });
});

// Auto-open the group containing the active nav item on page load
(function() {
  const activeItem = document.querySelector('.sidebar-group-items .nav-item.active');
  if (activeItem) {
    const group = activeItem.closest('.sidebar-group');
    group?.classList.add('open');
  }
})();

// ── Chart.js Enterprise Styling Default ────────────────────
if (typeof Chart !== 'undefined') {
  Chart.defaults.font.family = "'Plus Jakarta Sans', 'Inter', -apple-system, sans-serif";
  Chart.defaults.font.size = 12;
  Chart.defaults.color = '#64748B';
  Chart.defaults.plugins.legend.position = 'bottom';
  Chart.defaults.plugins.legend.labels.usePointStyle = true;
  Chart.defaults.plugins.legend.labels.padding = 16;
  // Smooth animations
  Chart.defaults.animation = { duration: 500, easing: 'easeInOutQuart' };
}

// ── Expose global HRMS360 utilities (keep legacy aliases) ──
window.HRMS360 = { confirm: hrmsConfirm, toast: hrmsToast };
window.EBTSystem = window.HRMS360;
window.EBT = window.HRMS360;

// ── Global Reusable "Other" Dropdown Handler ──
(function initOtherDropdowns() {
  function syncOtherField(selectEl, clearOnHide) {
    const targetId = selectEl.getAttribute('data-other-target');
    if (!targetId) return;
    const container = document.getElementById(targetId);
    if (!container) return;
    const input = container.querySelector('input, textarea');
    const sentinel = selectEl.getAttribute('data-other-value') || '__other__';
    const isOther = selectEl.value === sentinel;

    if (isOther) {
      container.style.display = 'block';
      container.classList.add('other-visible');
      if (input) {
        input.required = true;
        if (clearOnHide) input.focus();
      }
    } else {
      container.style.display = 'none';
      container.classList.remove('other-visible');
      if (input) {
        input.required = false;
        if (clearOnHide) input.value = '';
      }
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('select[data-other-target]').forEach(function (sel) {
      syncOtherField(sel, false);
      sel.addEventListener('change', function () {
        syncOtherField(sel, true);
      });
    });
  });
})();

// ── Preserve Sidebar Scroll Position Across Navigation ──
(function initSidebarScrollPersistence() {
  var KEY = 'hrms360_sidebar_scroll';
  document.addEventListener('DOMContentLoaded', function () {
    var sidebar = document.querySelector('.sidebar');
    if (!sidebar) return;
    var saved = sessionStorage.getItem(KEY);
    if (saved !== null) {
      var pos = parseInt(saved, 10);
      if (!isNaN(pos)) sidebar.scrollTop = pos;
    }
    sidebar.addEventListener('scroll', function () {
      sessionStorage.setItem(KEY, String(sidebar.scrollTop));
    }, { passive: true });
    sidebar.querySelectorAll('a').forEach(function (link) {
      link.addEventListener('click', function () {
        sessionStorage.setItem(KEY, String(sidebar.scrollTop));
      });
    });
  });
})();
