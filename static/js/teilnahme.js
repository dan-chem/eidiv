// Teilnehmerliste (Einsatz- und Dienst-Formular): Eingaben je Teilnahme freischalten, AGT-Minuten nur fuer AGT, Live-Suche.
// Teilnahme-Checkbox steuert Eingaben; AGT-Minuten nur für AGT-Mitglieder
(function(){
  const rows = document.querySelectorAll('#tn_tbody_active tr[data-search], #tn_tbody_jf tr[data-search]');
  function updateRow(tr){
    const isAGT = tr.getAttribute('data-agt') === '1';
    const cb = tr.querySelector('input[type="checkbox"]');
    const fun = tr.querySelector('input[name$="-fahrzeug_funktion"]');
    const agt = tr.querySelector('input[name$="-agt_minuten"]');
    const agtTd = agt ? agt.closest('td') : null;
    if (!cb || !fun || !agt || !agtTd) return;

    const checked = cb.checked;

    // Fahrzeug/Funktion nur bei Teilnahme
    fun.disabled = !checked;

    // AGT-Minuten:
    if (isAGT) {
      // AGT-Mitglied → Feld nur bei Teilnahme aktiv, keine starke Ausgrauung
      agt.disabled = !checked;
      agtTd.classList.remove('agt-off');
    } else {
      // KEIN AGT → Feld immer disabled und deutlich ausgegraut
      agt.value = "";
      agt.disabled = true;
      agtTd.classList.add('agt-off');
    }

    if (!checked) {
      fun.value = "";
      // bei AGT lassen wir agt leer, aber keine agt-off Markierung (nur Nicht-AGT ist "deutlich" grau)
      if (isAGT) agt.value = "";
    }
  }
  rows.forEach(tr => {
    const cb = tr.querySelector('input[type="checkbox"]');
    if (cb) {
      cb.addEventListener('change', () => updateRow(tr));
      updateRow(tr); // initial
    }
  });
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
  const sel = 'tr[data-search] input[type="checkbox"]';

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
