// Teilnehmerliste (Einsatz- und Dienst-Formular): Eingaben je Teilnahme freischalten, AGT-Minuten nur
// fuer AGT, Fahrzeugauswahl passend zum Abschnitt "Fahrzeuge", Live-Suche, Zaehler.
(function(){
  const rows = document.querySelectorAll('#tn_tbody_active tr[data-search], #tn_tbody_jf tr[data-search]');
  function updateRow(tr){
    const cb = tr.querySelector('input[name$="-selected"]');
    const agt = tr.querySelector('input[name$="-agt_minuten"]');
    if (!cb || !agt) return;
    const checked = cb.checked;

    // Fahrzeug, Gruppenführer und Maschinist nur bei Teilnahme
    tr.querySelectorAll('select[data-teilnahme-fahrzeug], input[name$="-gruppenfuehrer"], input[name$="-maschinist"]').forEach(feld => {
      feld.disabled = !checked;
      if (checked) return;
      if (feld.type === 'checkbox') feld.checked = false;
      else feld.value = '';
    });

    // AGT-Minuten nur für AGT-Mitglieder (sonst deutlich ausgegraut) und nur bei Teilnahme
    const isAGT = tr.getAttribute('data-agt') === '1';
    agt.disabled = !isAGT || !checked;
    if (agt.disabled) agt.value = '';
    agt.closest('td').classList.toggle('agt-off', !isAGT);
  }
  rows.forEach(tr => {
    tr.querySelector('input[name$="-selected"]')?.addEventListener('change', () => updateRow(tr));
    updateRow(tr); // initial
  });
})();

// Fahrzeugauswahl je Person: nur die oben gewählten Fahrzeuge (nur Funkrufname) und das Gerätehaus.
// Lauscht am document, also nachdem app.js (am body) gelöschte Zeilen ausgeblendet hat.
(function(){
  const auswahlen = document.querySelectorAll('select[data-teilnahme-fahrzeug]');
  const hinweis = document.querySelector('[data-fahrzeug-hinweis]');

  function gewaehlteFahrzeuge(){
    const fahrzeuge = new Map();
    document.querySelectorAll('select[data-exclusive-select="fahrzeug"]').forEach(select => {
      const row = select.closest('tr');
      if (!select.value || (row && row.style.display === 'none')) return;
      fahrzeuge.set(select.value, select.selectedOptions[0].dataset.funkrufname);
    });
    return fahrzeuge;
  }

  function aktualisiere(){
    const fahrzeuge = gewaehlteFahrzeuge();
    let entfernt = 0;
    auswahlen.forEach(select => {
      const bisher = select.value;
      // "—" und "Gerätehaus" bleiben immer stehen
      Array.from(select.options).forEach(option => { if (/^\d+$/.test(option.value)) option.remove(); });
      fahrzeuge.forEach((name, id) => select.add(new Option(name, id)));
      select.value = bisher;
      if (select.selectedIndex === -1) { select.value = ''; entfernt += 1; }
    });
    if (entfernt && hinweis) {
      hinweis.textContent = (entfernt === 1 ? 'Bei 1 Person' : `Bei ${entfernt} Personen`)
        + ' wurde das Fahrzeug zurückgesetzt, weil es oben nicht mehr ausgewählt ist. Bitte neu zuordnen.';
      hinweis.hidden = false;
    }
  }
  document.addEventListener('change', event => {
    if (event.target.matches('select[data-exclusive-select="fahrzeug"]')) aktualisiere();
  });
  document.addEventListener('click', event => {
    if (event.target.closest('[data-action="remove-form-row"]')) aktualisiere();
  });
  document.addEventListener('htmx:afterSwap', aktualisiere);
  aktualisiere();
})();

// Live-Suche: nur Datenzeilen filtern (nicht die Buchstaben-Köpfe)
(function(){
  const q = document.getElementById('memberFilterEinsatz') || document.getElementById('memberFilterDienst');
  const containers = ['tn_tbody_active', 'tn_tbody_jf']
    .map(id => document.getElementById(id))
    .filter(Boolean);

  function filterRows(){
    const term = (q?.value || '').trim().toLowerCase();
    containers.forEach(tb => {
      tb.querySelectorAll('tr[data-search]').forEach(tr => {
        const hay = (tr.dataset.search || '').toLowerCase();
        const show = !term || hay.includes(term);
        tr.style.display = show ? '' : 'none';
      });
    });
  }
  if (q) {
    q.addEventListener('input', filterRows);
    filterRows();
  }
})();

// Zähler in der Speicherleiste: Anzahl der ausgewählten Personen (davon Jugendfeuerwehr)
(function(){
  const zaehler = document.querySelector('[data-teilnehmer-zaehler]');
  if (!zaehler) return;
  const gesamtEl = zaehler.querySelector('[data-zaehler-gesamt]');
  const wortEl = zaehler.querySelector('[data-zaehler-wort]');
  const jfWrap = zaehler.querySelector('[data-zaehler-jf-wrap]');
  const jfEl = zaehler.querySelector('[data-zaehler-jf]');
  const sel = 'tr[data-search] input[name$="-selected"]';

  function zaehle(){
    const aktiv = document.querySelectorAll('#tn_tbody_active ' + sel + ':checked').length;
    const jf = document.querySelectorAll('#tn_tbody_jf ' + sel + ':checked').length;
    const gesamt = aktiv + jf;
    gesamtEl.textContent = gesamt;
    wortEl.textContent = gesamt === 1 ? 'Person' : 'Personen';
    jfEl.textContent = jf;
    jfWrap.hidden = jf === 0;
  }
  document.querySelectorAll('#tn_tbody_active ' + sel + ', #tn_tbody_jf ' + sel)
    .forEach(cb => cb.addEventListener('change', zaehle));
  zaehle();
})();
