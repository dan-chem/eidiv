// Gemeinsames JavaScript fuer alle Seiten (eingebunden in templates/base.html).
// Kein Inline-JavaScript in Templates: die Content-Security-Policy erlaubt nur Skripte von 'self'.

document.body.addEventListener('htmx:afterOnLoad', function (evt) {
  const btn = evt.detail.requestConfig ? evt.detail.requestConfig.elt : null;
  if (!btn) return;
  const prefix = btn.dataset.formsetPrefix;
  if (!prefix) return;
  const total = document.querySelector(`input[name="${prefix}-TOTAL_FORMS"]`);
  if (total) total.value = String(parseInt(total.value || "0") + 1);
  updateExclusiveSelectOptions();
});

document.body.addEventListener('click', function (e) {
  const btn = e.target.closest('[data-action="remove-form-row"]');
  if (!btn) return;
  e.preventDefault();
  const formPrefix = btn.dataset.formPrefix; // z.B. vf-3
  if (!formPrefix) return;
  // Name der DELETE-Checkbox für dieses Formular
  const deleteName = `${formPrefix}-DELETE`;
  // Die Zeile ist die nächste tr-Element an oder über dem Button
  const row = btn.closest('tr');
  if (!row) return;
  // Suche nach existierender DELETE input/checkbox
  let del = row.querySelector(`input[name="${deleteName}"]`);
  if (del) {
    // existierende Checkbox (bei gespeicherten Objekten) ankreuzen und ausblenden
    if (del.type === 'checkbox') del.checked = true;
    else del.value = 'on';
    row.style.display = 'none';
    updateExclusiveSelectOptions();
    return;
  }
  // Für neue, noch nicht gespeicherte Formulare: fügen wir ein verstecktes DELETE-Feld hinzu (Wert 'on')
  del = document.createElement('input');
  del.type = 'hidden';
  del.name = deleteName;
  del.value = 'on';
  row.appendChild(del);
  row.style.display = 'none';
  updateExclusiveSelectOptions();
});

function updateExclusiveSelectOptions() {
  const selects = document.querySelectorAll('select[data-exclusive-select]');
  const groups = {};
  selects.forEach(function (select) {
    const row = select.closest('tr');
    if (row && row.style.display === 'none') return;
    const group = select.dataset.exclusiveSelect;
    groups[group] = groups[group] || [];
    groups[group].push(select);
  });
  Object.values(groups).forEach(function (groupSelects) {
    const selectedValues = new Set(
      groupSelects.map(function (select) { return select.value; }).filter(Boolean)
    );
    groupSelects.forEach(function (select) {
      Array.from(select.options).forEach(function (option) {
        const selectedElsewhere = option.value && option.value !== select.value && selectedValues.has(option.value);
        option.hidden = Boolean(selectedElsewhere);
        option.disabled = Boolean(selectedElsewhere);
      });
    });
  });
}
document.addEventListener('change', function (event) {
  if (event.target.matches('select[data-exclusive-select]')) {
    updateExclusiveSelectOptions();
  }
});
document.body.addEventListener('htmx:afterSwap', updateExclusiveSelectOptions);
updateExclusiveSelectOptions();

const guardedForms = document.querySelectorAll('form[data-disable-on-submit]');
guardedForms.forEach(function (form) {
  form.addEventListener('submit', function (event) {
    if (form.dataset.submitting === 'true') {
      event.preventDefault();
      return;
    }
    form.dataset.submitting = 'true';
    const button = form.querySelector('button[type="submit"][data-saving-button]');
    if (!button) return;
    button.disabled = true;
    button.classList.add('btn-saving');
    button.querySelector('[data-label-default]')?.classList.add('hidden');
    button.querySelector('[data-label-saving]')?.classList.remove('hidden');
  });
});
// Enter speichert nie, auch nicht auf dem Speichern-Button: Ein versehentliches Enter (z. B. im
// Mitgliederfilter) wuerde sonst einen unvollstaendigen Bericht speichern und verschicken.
// Erlaubt bleibt Enter fuer Zeilenumbrueche in Textfeldern, Links und Buttons, die nichts absenden.
document.addEventListener('keydown', function (event) {
  if (event.key !== 'Enter' || !event.target.closest('form[data-disable-on-submit]')) return;
  if (event.target.closest('textarea, a, button[type="button"]')) return;
  event.preventDefault();
});
window.addEventListener('pageshow', function () {
  guardedForms.forEach(function (form) {
    form.dataset.submitting = 'false';
    const button = form.querySelector('button[type="submit"][data-saving-button]');
    if (!button) return;
    button.disabled = false;
    button.classList.remove('btn-saving');
    button.querySelector('[data-label-default]')?.classList.remove('hidden');
    button.querySelector('[data-label-saving]')?.classList.add('hidden');
  });
});

// Tastenkuerzel auf der Startseite: E = neuer Einsatz, D = neuer Dienst.
// Die Ziel-URLs stehen als data-Attribute in templates/index.html.
(function () {
  const ziel = document.getElementById('tastenkuerzel');
  if (!ziel) return;
  document.addEventListener('keydown', function (e) {
    if (e.target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
    if (e.key === 'e' || e.key === 'E') { window.location.href = ziel.dataset.einsatzUrl; }
    if (e.key === 'd' || e.key === 'D') { window.location.href = ziel.dataset.dienstUrl; }
  });
})();
