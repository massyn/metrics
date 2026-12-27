// Narrow a list as the user types, and by any drop-downs beside the search box.
const filterInput = document.getElementById('collectorFilter');
if (filterInput) {
  const rows = Array.from(document.querySelectorAll('[data-filter]'));
  const selects = Array.from(document.querySelectorAll('select[data-filter-key]'));
  const noResults = document.getElementById('collectorNoResults');
  const apply = () => {
    const term = filterInput.value.trim().toLowerCase();
    let visible = 0;
    rows.forEach(row => {
      const match = row.dataset.filter.includes(term)
        && selects.every(s => !s.value || row.dataset[s.dataset.filterKey] === s.value);
      row.classList.toggle('d-none', !match);
      if (match) visible += 1;
    });
    noResults.classList.toggle('d-none', visible !== 0);
  };
  filterInput.addEventListener('input', apply);
  selects.forEach(s => s.addEventListener('change', apply));
  apply();  // the browser keeps the choices when coming back to the page
}
