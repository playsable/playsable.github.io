// Leave the built-in player intact without JS. No request for the movie until Play.
const section = document.getElementById("first-person");
if (section) {
  const film = section.querySelector("video");
  const start = section.querySelector(".sight-start");
  const error = section.querySelector(".sight-error");
  const controls = () => {
    const focused = document.activeElement === start;
    start.hidden = true;
    film.controls = true;
    if (focused) film.focus({preventScroll: true});
  };
  film.addEventListener("error", () => {
    controls();
    error.hidden = false;
  }, true);
  if (!film.error && film.canPlayType("video/mp4")) {
    start.addEventListener("click", () => {
      controls();
      // Keep play() inside the user gesture, including on iOS.
      film.play()?.catch(() => {
        if (film.error) error.hidden = false;
      });
    });
    film.controls = false;
    start.hidden = false;
  }
  // Never start again in the background or play over the main trailer.
  const pause = () => {
    if (!film.paused && document.pictureInPictureElement !== film) film.pause();
  };
  document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); });
  document.addEventListener("play", event => { if (event.target !== film) pause(); }, true);
}
