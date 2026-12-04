/* OMNIA EXCHANGE — page interactions only. Market data is handled by Binance modules. */
(function () {
  "use strict";

  function setupMobileMenu() {
    const toggle = document.getElementById("mobileMenuToggle");
    const nav = document.getElementById("mainNav");
    if (!toggle || !nav) return;
    toggle.addEventListener("click", () => {
      const isOpen = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", String(isOpen));
    });
    nav.querySelectorAll("a").forEach((link) => link.addEventListener("click", () => {
      nav.classList.remove("open");
      toggle.setAttribute("aria-expanded", "false");
    }));
  }

  function setupEmbers() {
    const canvas = document.getElementById("emberCanvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let width = 0, height = 0, particles = [];
    const createParticle = (randomY = false) => ({
      x: Math.random() * width,
      y: randomY ? Math.random() * height : height + 8,
      radius: Math.random() * 1.7 + .4,
      speed: Math.random() * .34 + .12,
      drift: (Math.random() - .5) * .38,
      alpha: Math.random() * .45 + .12
    });
    const resize = () => {
      width = canvas.width = window.innerWidth;
      height = canvas.height = window.innerHeight;
      particles = Array.from({ length: Math.min(45, Math.floor(width / 28)) }, () => createParticle(true));
    };
    const frame = () => {
      ctx.clearRect(0, 0, width, height);
      particles.forEach((particle, index) => {
        particle.y -= particle.speed;
        particle.x += particle.drift + Math.sin((particle.y + index) / 48) * .16;
        if (particle.y < -8) particles[index] = createParticle();
        ctx.beginPath();
        ctx.fillStyle = "rgba(255, " + (90 + Math.floor(particle.alpha * 80)) + ", 54, " + particle.alpha + ")";
        ctx.shadowColor = "rgba(255,65,40,.6)";
        ctx.shadowBlur = 8;
        ctx.arc(particle.x, particle.y, particle.radius, 0, Math.PI * 2);
        ctx.fill();
      });
      ctx.shadowBlur = 0;
      window.requestAnimationFrame(frame);
    };
    resize();
    window.addEventListener("resize", resize);
    window.requestAnimationFrame(frame);
  }

  document.addEventListener("DOMContentLoaded", () => {
    const year = document.getElementById("currentYear");
    if (year) year.textContent = new Date().getFullYear();
    setupMobileMenu();
    setupEmbers();
  });
})();
