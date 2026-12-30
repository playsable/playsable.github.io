// Switch the scenery on request. A slow image must never win over a later pick.
const hero = document.getElementById('trailer');
const album = hero?.querySelector('.atlas');
if (album) {
  const choices = [...album.querySelectorAll('[data-place]')];
  const label = album.querySelector('.plate strong');
  const mode = album.querySelector('.plate small');
  let requested;
  async function visit(button) {
    requested = button;
    const { place, file } = button.dataset;
    const sky = hero.querySelector('[data-shot="' + place + '"]');
    album.removeAttribute('aria-busy');
    if (place === hero.dataset.view) {
      label.textContent = button.getAttribute('aria-label');
      mode.textContent = button.dataset.mode;
      return;
    }
    if (file && sky && !sky.childElementCount) {
      const img = new Image();
      img.alt = '';
      album.setAttribute('aria-busy', 'true');
      img.src = file;
      try {
        if (img.decode) await img.decode();
        else await new Promise((ok, fail) => { img.onload = ok; img.onerror = fail; });
      } catch {
        if (requested === button) {
          album.removeAttribute('aria-busy');
          label.textContent = 'Couldn’t load this view';
          mode.textContent = 'Try again';
        }
        return;
      }
      if (requested !== button) return;
      sky.replaceChildren(img);
      album.removeAttribute('aria-busy');
    }
    for (const item of choices) item.setAttribute('aria-pressed', String(item === button));
    label.textContent = button.getAttribute('aria-label');
    mode.textContent = button.dataset.mode;
    hero.dataset.view = place;
  }
  choices.forEach((button, i) => {
    button.addEventListener('click', () => visit(button));
    button.addEventListener('keydown', event => {
      const n = choices.length;
      const index = {ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: n - 1}[event.key];
      if (index === undefined) return;
      event.preventDefault();
      const next = choices[(n + index) % n];
      next.focus({ preventScroll: true });
      visit(next);
    });
  });
  album.hidden = false;
  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver(([entry]) => {
      hero.classList.toggle('sky-still', !entry.isIntersecting);
    });
    observer.observe(hero);
  }
}
