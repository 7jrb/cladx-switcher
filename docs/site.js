/* Cladx Switcher site: language menu, Lenis smooth scroll and a few GSAP ScrollTrigger moments.
   Everything is visible without this file. With "reduce motion" on, only the language menu runs. */
(() => {
  "use strict";

  // Language menu: close on a click outside or on Escape.
  const langs = document.querySelector(".langs");
  if (langs) {
    document.addEventListener("click", (e) => { if (langs.open && !langs.contains(e.target)) langs.open = false; });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && langs.open) { langs.open = false; langs.querySelector("summary").focus(); }
    });
  }

  // Star count next to the GitHub link; the link works without it.
  const stars = document.querySelector(".top .stars");
  if (stars && window.fetch) {
    fetch("https://api.github.com/repos/7jrb/cladx-switcher")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d && d.stargazers_count > 0) {
          stars.textContent = d.stargazers_count.toLocaleString(document.documentElement.lang);
          stars.hidden = false;
        }
      })
      .catch(() => {});
  }

  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const { gsap, ScrollTrigger, Lenis } = window;
  if (reduce || !gsap || !ScrollTrigger) return;
  gsap.registerPlugin(ScrollTrigger);
  const rtl = document.documentElement.dir === "rtl";

  // Smooth scroll, driven by GSAP's ticker so ScrollTrigger and Lenis share one frame.
  if (Lenis) {
    const lenis = new Lenis({ lerp: 0.11, anchors: { offset: -96 }, stopInertiaOnNavigate: true });
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add((t) => lenis.raf(t * 1000));
    gsap.ticker.lagSmoothing(0);
  }

  // Hero: the app slab sinks and the emblem rises as you scroll away.
  const shot = document.querySelector(".hero-shot");
  if (shot) {
    gsap.to(shot, {
      "--slab-y": "70px", "--mark-y": "-90px", ease: "none",
      scrollTrigger: { trigger: ".hero", start: "top top", end: "bottom top", scrub: true },
    });
  }

  // Sections arrive once, a few at a time. Opacity only, so nothing leaves the tab order.
  const items = gsap.utils.toArray([
    ".band .head", ".what > img", ".limits .frame", ".stat", "#relay .frame", ".features li", ".tile",
    ".steps li", ".table-wrap", ".term", ".agents > div", ".privacy > img", ".promises > div", ".faq-list details", ".cta",
  ].join(","));
  gsap.set(items, { opacity: 0, y: 26 });
  ScrollTrigger.batch(items, {
    start: "top 90%", once: true,
    onEnter: (batch) => gsap.to(batch, { opacity: 1, y: 0, duration: 0.8, ease: "power3.out", stagger: 0.07, overwrite: true }),
  });

  // Usage rings fill and their numbers count up.
  document.querySelectorAll(".stat").forEach((stat) => {
    const ring = stat.querySelector(".ring");
    const value = stat.querySelector(".v");
    if (!ring || !value) return;
    const target = parseFloat(getComputedStyle(ring).getPropertyValue("--p")) || 0;
    const text = value.textContent;
    const state = { p: 0 };
    ring.style.setProperty("--p", "0");
    value.textContent = text.replace(/\d+/, "0");
    ScrollTrigger.create({
      trigger: stat, start: "top 88%", once: true,
      onEnter: () => gsap.to(state, {
        p: target, duration: 1.5, ease: "power2.out", delay: 0.15,
        onUpdate: () => {
          ring.style.setProperty("--p", state.p.toFixed(2));
          value.textContent = text.replace(/\d+/, String(Math.round(state.p)));
        },
      }),
    });
  });

  // The gold line between the four steps draws itself.
  const steps = document.querySelector(".steps");
  if (steps) {
    gsap.fromTo(steps, { "--line": 0 }, {
      "--line": 1, ease: "none",
      scrollTrigger: { trigger: steps, start: "top 82%", end: "top 40%", scrub: 0.6 },
    });
  }

  // The emblem in the download panel turns slowly as it passes.
  const ctaMark = document.querySelector(".cta img");
  if (ctaMark) {
    gsap.fromTo(ctaMark, { y: 36, rotate: rtl ? 5 : -5 }, {
      y: -36, rotate: rtl ? -5 : 5, ease: "none",
      scrollTrigger: { trigger: ".cta", start: "top bottom", end: "bottom top", scrub: true },
    });
  }

  window.addEventListener("load", () => ScrollTrigger.refresh());
})();
