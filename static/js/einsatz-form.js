// Einsatz-Formular: Abschnitte Brand/THL je nach Einsatzkategorie ein- und ausblenden.
(function() {
  const katSelect = document.getElementById("id_stichwort_kategorie");
  const brand = document.getElementById("brand-section");
  const thl = document.getElementById("thl-section");

  function hideBoth() {
    brand?.classList.add("hidden");
    thl?.classList.add("hidden");
  }
  function showBrand() {
    brand?.classList.remove("hidden");
    thl?.classList.add("hidden");
  }
  function showTHL() {
    thl?.classList.remove("hidden");
    brand?.classList.add("hidden");
  }
  function updateSectionsByKat() {
    const kat = (katSelect?.value || "").toLowerCase();
    if (kat === "brand") {
      showBrand();
    } else if (kat === "thl" || kat === "abc") {
      showTHL();
    } else if (kat === "info" || kat === "sonstig" || kat === "") {
      hideBoth();
    } else {
      hideBoth();
    }
  }
  if (katSelect) {
    updateSectionsByKat();            // Initial
    katSelect.addEventListener("change", updateSectionsByKat);
  }
})();
