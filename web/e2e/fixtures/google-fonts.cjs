// Next's webpack test hook: render with a local fallback during offline tests.
module.exports = new Proxy({}, {
  get: (_target, url) => typeof url === "string" && url.startsWith("https://fonts.googleapis.com/")
    ? "@font-face { font-family: test; font-style: normal; font-weight: 100 900; src: local(Arial); }"
    : undefined,
});
