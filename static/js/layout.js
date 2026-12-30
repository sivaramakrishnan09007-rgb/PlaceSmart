/* Place Smart — layout behaviours
   Sidebar drawer, Bootstrap dropdown keyboard handling, and UI state helpers.
   Progressive enhancement only: every page works without JavaScript. */

(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    var shell = document.querySelector(".app-shell");
    var toggle = document.querySelector("[data-sidebar-toggle]");
    var backdrop = document.querySelector(".sidebar-backdrop");

    function closeDrawer() {
      if (shell) shell.classList.remove("is-drawer-open");
      if (toggle) toggle.setAttribute("aria-expanded", "false");
    }

    if (toggle && shell) {
      toggle.addEventListener("click", function () {
        var open = shell.classList.toggle("is-drawer-open");
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
      });
    }
    if (backdrop) backdrop.addEventListener("click", closeDrawer);
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") closeDrawer();
    });

    // Auto-dismiss flash banners after 6s (announced via ARIA live region).
    document.querySelectorAll("[data-autodismiss]").forEach(function (alertEl) {
      window.setTimeout(function () {
        alertEl.classList.remove("show");
        window.setTimeout(function () { alertEl.remove(); }, 300);
      }, 6000);
    });

    // Immediate client-side format check for file inputs (server still validates).
    document.querySelectorAll('input[type="file"][accept]').forEach(function (input) {
      input.addEventListener("change", function () {
        var file = input.files && input.files[0];
        var container = input.closest("form");
        var errEl = container ? container.querySelector(".field-error[id$='FormatError']") : null;
        if (errEl) {
          errEl.textContent = "";
          errEl.classList.add("d-none");
        }
        input.classList.remove("is-invalid");
        if (!file) return;

        var allowed = (input.getAttribute("accept") || "")
          .split(",")
          .map(function (s) { return s.trim().toLowerCase().replace(/^\./, ""); })
          .filter(Boolean);
        var ext = (file.name.split(".").pop() || "").toLowerCase();
        var maxMb = Number(input.getAttribute("data-max-mb") || "5");
        var message = "";

        if (allowed.length && allowed.indexOf(ext) === -1) {
          message = "Invalid file format. Please upload: " + allowed.map(function (e) { return e.toUpperCase(); }).join(", ") + ".";
        } else if (file.size > maxMb * 1024 * 1024) {
          message = "File is too large. Maximum allowed size is " + maxMb + " MB.";
        }

        if (message) {
          input.value = "";
          input.classList.add("is-invalid");
          if (errEl) {
            errEl.textContent = message;
            errEl.classList.remove("d-none");
          }
        }
      });
    });
  });
})();
