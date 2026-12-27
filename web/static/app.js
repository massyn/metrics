// Used by both apps: the sidebar on small screens and table rows that open a page.
document.getElementById('sidebarToggle')?.addEventListener('click', () => {
  document.getElementById('sidebar').classList.toggle('open');
});

document.querySelectorAll('.clickable-row').forEach((row) => {
  row.addEventListener('click', (event) => {
    if (!event.target.closest('a')) {
      window.location = row.dataset.href;
    }
  });
});
