/* Place Smart — exam window behaviour
   Countdown timer, periodic autosave, question palette and the submit guard.

   Progressive enhancement: with JavaScript off the page is still a normal form
   that posts every answer to the submit endpoint. Everything here only makes
   the timed experience nicer; the server re-checks the clock on every request. */

(function () {
  "use strict";

  var AUTOSAVE_INTERVAL_MS = 20000;
  var WARN_SECONDS = 60;

  document.addEventListener("DOMContentLoaded", function () {
    var form = document.getElementById("attempt-form");
    if (!form) return;

    var timerEl = document.getElementById("exam-timer");
    var timerValueEl = document.getElementById("exam-timer-value");
    var autosaveStateEl = document.getElementById("autosave-state");
    var modalAnsweredEl = document.getElementById("modal-answered");
    var autosaveUrl = form.getAttribute("data-autosave-url");
    var csrfInput = form.querySelector('input[name="csrf_token"]');
    var questions = Array.prototype.slice.call(form.querySelectorAll(".exam-question"));
    var totalQuestions = questions.length;

    var remaining = parseInt(form.getAttribute("data-remaining"), 10) || 0;
    var submitting = false;
    var saving = false;

    function pad(value) {
      return (value < 10 ? "0" : "") + value;
    }

    function renderTimer() {
      var minutes = Math.floor(remaining / 60);
      var seconds = remaining % 60;
      timerValueEl.textContent = pad(minutes) + ":" + pad(seconds);
      if (timerEl) {
        timerEl.classList.toggle("is-critical", remaining <= WARN_SECONDS);
      }
    }

    function selectedIndex(questionEl) {
      var checked = questionEl.querySelector('input[type="radio"]:checked');
      return checked ? checked.value : null;
    }

    function isMarked(questionEl) {
      var box = questionEl.querySelector('input[type="checkbox"]');
      return !!(box && box.checked);
    }

    function countAnswered() {
      return questions.filter(function (el) {
        return selectedIndex(el) !== null;
      }).length;
    }

    function refreshPalette() {
      var answered = 0;
      var marked = 0;

      questions.forEach(function (el) {
        var button = document.querySelector(
          '.palette-btn[data-target="' + el.id + '"]'
        );
        var hasAnswer = selectedIndex(el) !== null;
        var hasMark = isMarked(el);
        if (hasAnswer) answered += 1;
        if (hasMark) marked += 1;
        if (button) {
          button.classList.toggle("is-answered", hasAnswer);
          button.classList.toggle("is-marked", hasMark);
        }
      });

      setText("count-answered", answered);
      setText("count-marked", marked);
      setText("count-unanswered", totalQuestions - answered);
      if (modalAnsweredEl) modalAnsweredEl.textContent = answered;
    }

    function setText(id, value) {
      var el = document.getElementById(id);
      if (el) el.textContent = value;
    }

    function answersPayload() {
      return questions.map(function (el) {
        return {
          question_id: parseInt(el.getAttribute("data-question-id"), 10),
          selected_index: selectedIndex(el),
          marked: isMarked(el)
        };
      });
    }

    function autosave() {
      if (submitting || saving || !autosaveUrl) return;
      saving = true;
      if (autosaveStateEl) {
        autosaveStateEl.innerHTML = '<i class="bi bi-arrow-repeat"></i> Saving…';
      }

      fetch(autosaveUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfInput ? csrfInput.value : ""
        },
        body: JSON.stringify({ answers: answersPayload() }),
        credentials: "same-origin"
      })
        .then(function (response) {
          return response.json().then(function (data) {
            return { status: response.status, data: data };
          });
        })
        .then(function (result) {
          if (result.data && result.data.redirect) {
            window.location.href = result.data.redirect;
            return;
          }
          if (result.data && typeof result.data.remaining_seconds === "number") {
            remaining = result.data.remaining_seconds;
            renderTimer();
          }
          if (autosaveStateEl) {
            autosaveStateEl.innerHTML =
              '<i class="bi bi-cloud-check"></i> Saved ' + (result.data.saved_at || "");
          }
        })
        .catch(function () {
          if (autosaveStateEl) {
            autosaveStateEl.innerHTML =
              '<i class="bi bi-cloud-slash"></i> Offline — will retry';
          }
        })
        .then(function () {
          saving = false;
        });
    }

    function submitNow() {
      submitting = true;
      form.submit();
    }

    // --- countdown --------------------------------------------------------
    renderTimer();
    var tick = window.setInterval(function () {
      if (submitting) return;
      remaining -= 1;
      renderTimer();
      if (remaining <= 0) {
        window.clearInterval(tick);
        autosave();
        submitNow();
      }
    }, 1000);

    // --- autosave ---------------------------------------------------------
    window.setInterval(autosave, AUTOSAVE_INTERVAL_MS);

    // --- palette ----------------------------------------------------------
    document.querySelectorAll(".palette-btn").forEach(function (button) {
      button.addEventListener("click", function () {
        var target = document.getElementById(button.getAttribute("data-target"));
        if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });

    form.addEventListener("change", refreshPalette);
    var modal = document.getElementById("submitModal");
    if (modal) {
      modal.addEventListener("show.bs.modal", refreshPalette);
    }

    form.addEventListener("submit", function () {
      submitting = true;
      if (autosaveStateEl) {
        autosaveStateEl.innerHTML = '<i class="bi bi-arrow-repeat"></i> Submitting…';
      }
    });

    window.addEventListener("beforeunload", function (event) {
      if (submitting) return;
      event.preventDefault();
      event.returnValue = "";
      return "";
    });

    refreshPalette();
  });
})();
