document.addEventListener('submit', async function (event) {
  const form = event.target;
  if (!form.matches('form[action*="/save"]')) return;
  event.preventDefault();

  const button = form.querySelector('button[type="submit"], button:not([type])');
  const field = form.querySelector('input[name="saved"]');
  if (!button || !field) return;

  const oldText = button.textContent;
  button.disabled = true;
  button.textContent = 'Saving...';

  try {
    const response = await fetch(form.action, {
      method: 'POST',
      body: new FormData(form),
      headers: {'X-Requested-With': 'XMLHttpRequest'}
    });
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error('Save failed');

    field.value = result.saved ? '0' : '1';
    button.textContent = result.saved ? 'Remove from saved' : 'Save job';
    form.dataset.saved = result.saved ? '1' : '0';

    const shortcut = document.querySelector('#saved-job-shortcut');
    if (shortcut) {
      const count = shortcut.querySelector('[data-saved-count]');
      if (count) {
        const current = Number(count.textContent || 0);
        count.textContent = Math.max(0, current + (result.saved ? 1 : -1));
      }
    }
  } catch (error) {
    button.textContent = oldText;
    alert('The save action could not be completed. Please try again.');
  } finally {
    button.disabled = false;
  }
});

document.addEventListener('change', async function(e) {
  const s = e.target;
  if (!s.matches('.inline-status-form select')) return;
  const f = s.closest('form'), msg = f.querySelector('.status-save-indicator');
  const old = s.dataset.previous || s.value;
  s.disabled = true; msg.textContent = 'Saving...';
  try {
    const r = await fetch(f.action, {
      method: 'POST', body: new FormData(f),
      headers: {'X-Requested-With': 'XMLHttpRequest'}
    });
    const d = await r.json();
    if (!r.ok || !d.ok) throw Error();
    s.dataset.previous = s.value;
    msg.textContent = 'Saved';
    msg.className = 'status-save-indicator saved';
  } catch (_) {
    s.value = old; msg.textContent = 'Not saved';
    msg.className = 'status-save-indicator error';
  } finally {
    s.disabled = false;
    setTimeout(() => { msg.textContent = ''; }, 2500);
  }
});
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.inline-status-form select').forEach(s => s.dataset.previous = s.value);
});


/* Optional ineligible-job visibility filter */
(function () {
  function initIneligibleFilter() {
    const toggle = document.getElementById("hide-ineligible-control");
    if (!toggle) return;

    const key = "hideIneligibleJobs";
    try {
      toggle.checked = localStorage.getItem(key) === "1";
    } catch (_) {}

    function applyFilter() {
      const hide = toggle.checked;
      document.querySelectorAll(".job").forEach(function (card) {
        const ineligible = !!card.querySelector(".tag.bad");
        card.hidden = hide && ineligible;
      });
      try {
        localStorage.setItem(key, hide ? "1" : "0");
      } catch (_) {}
    }

    toggle.addEventListener("change", applyFilter);
    applyFilter();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initIneligibleFilter);
  } else {
    initIneligibleFilter();
  }
})();


/* Client-side application status filter */
(function () {
  function initApplicationStatusFilter() {
    const filter = document.getElementById("application-status-filter");
    const count = document.getElementById("status-filter-count");
    if (!filter || !count) return;

    try {
      filter.value = localStorage.getItem("applicationStatusFilter") || "all";
    } catch (_) {}

    function apply() {
      const selected = filter.value;
      let shown = 0;
      let total = 0;

      document.querySelectorAll(".job").forEach(function (card) {
        total++;
        const selector = card.querySelector(".inline-status-form select");
        const status = selector ? selector.value : "Interested";
        const match = selected === "all" || status === selected;
        card.dataset.statusFilterHidden = match ? "0" : "1";
        card.hidden = !match;
        if (match) shown++;
      });

      count.textContent = shown + " of " + total + " shown";
      try {
        localStorage.setItem("applicationStatusFilter", selected);
      } catch (_) {}
    }

    filter.addEventListener("change", apply);
    document.querySelectorAll(".inline-status-form select").forEach(function (select) {
      select.addEventListener("change", apply);
    });
    apply();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initApplicationStatusFilter);
  } else {
    initApplicationStatusFilter();
  }
})();
