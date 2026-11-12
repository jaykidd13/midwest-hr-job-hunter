(() => {
  "use strict";

  const filterFields = ["q", "region", "status", "industry"];

  function initializeEmployerFilters() {
    const forms = [...document.querySelectorAll("form")];

    const form = forms.find(item =>
      filterFields.some(name =>
        item.querySelector(`[name="${name}"]`)
      )
    );

    if (!form || form.dataset.enhanced === "true") return;
    form.dataset.enhanced = "true";

    const search = form.querySelector('[name="q"]');
    const selects = form.querySelectorAll("select");
    const submit = form.querySelector(
      'button[type="submit"], input[type="submit"]'
    );

    let timer;

    function submitFilters() {
      if (form.dataset.submitting === "true") return;
      form.dataset.submitting = "true";
      if (submit) {
        submit.disabled = true;
        submit.setAttribute("aria-busy", "true");
      }
      form.requestSubmit();
    }

    if (search) {
      search.setAttribute("aria-label", "Search employers");
      search.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(submitFilters, 500);
      });
    }

    selects.forEach(select => {
      select.addEventListener("change", submitFilters);
    });

    const clear = document.createElement("button");
    clear.type = "button";
    clear.className = "filter-clear";
    clear.textContent = "Clear filters";
    clear.setAttribute("aria-label", "Clear all employer filters");

    clear.addEventListener("click", () => {
      form.querySelectorAll("input").forEach(input => {
        if (input.type === "hidden" || input.type === "submit") return;
        input.value = "";
      });
      selects.forEach(select => { select.selectedIndex = 0; });
      submitFilters();
    });

    form.appendChild(clear);
  }

  document.addEventListener("DOMContentLoaded", initializeEmployerFilters);
})();


/* KAIZEN: automatic employer research and verification */
(() => {
  "use strict";

  function initializeResearchRunner() {
    const button = document.getElementById("regional-batch-research");
    const verifyButton = document.getElementById("regional-batch-verify");

    if (!button || button.dataset.runnerReady === "true") return;

    const researchForm = button.closest("form");
    const verifyForm = verifyButton && verifyButton.closest("form");
    if (!researchForm) return;

    button.dataset.runnerReady = "true";

    const panel = document.createElement("section");
    panel.className = "research-progress";
    panel.setAttribute("aria-live", "polite");
    panel.innerHTML = `
      <strong class="research-progress-title">Research progress</strong>
      <div class="research-progress-track">
        <div class="research-progress-fill"></div>
      </div>
      <p class="research-progress-message">Ready to research employers.</p>
    `;
    researchForm.insertAdjacentElement("afterend", panel);

    const fill = panel.querySelector(".research-progress-fill");
    const message = panel.querySelector(".research-progress-message");

    function update(text, percent) {
      message.textContent = text;
      fill.style.width = Math.max(0, Math.min(100, percent)) + "%";
    }

    async function run() {
      if (button.disabled) return;

      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      const originalText = button.textContent;
      button.textContent = "Research running...";

      let totalProcessed = 0;
      let totalFound = 0;
      let totalFailed = 0;
      let remaining = null;
      let batches = 0;

      try {
        while (true) {
          update(
            `Researching batch ${batches + 1}. ${totalProcessed} employers inspected so far.`,
            batches === 0 ? 3 : 10
          );

          const response = await fetch(researchForm.action, {
            method: "POST",
            body: new FormData(researchForm),
            headers: { "X-Requested-With": "XMLHttpRequest" },
            credentials: "same-origin"
          });

          if (!response.ok) {
            throw new Error("Research request failed: HTTP " + response.status);
          }

          const result = await response.json();
          batches++;
          totalProcessed += result.processed || 0;
          totalFound += result.found || 0;
          totalFailed += result.failed || 0;
          remaining = result.remaining;

          update(
            `${totalProcessed} inspected, ${totalFound} ATS boards found, ` +
            `${totalFailed} errors. ${remaining} career pages remain.`,
            remaining === 0 ? 85 : Math.min(80, batches * 8)
          );

          if (remaining === 0) break;

          if (!result.processed) {
            throw new Error(
              "Research stopped without processing another employer. " +
              "Remaining: " + remaining
            );
          }
        }

        update(
          `Research complete. ${totalProcessed} inspected, ` +
          `${totalFound} ATS boards found. Starting feed verification...`,
          90
        );

        if (verifyForm) {
          let offset = 0;
          let verificationRemaining = null;
          const verificationTotals = {
            checked: 0, verified: 0, promoted: 0,
            already_active: 0, failed: 0, skipped: 0
          };

          while (true) {
            const verificationBody = new FormData(verifyForm);
            verificationBody.set("offset", String(offset));

            const verification = await fetch(verifyForm.action, {
              method: "POST",
              body: verificationBody,
              headers: { "X-Requested-With": "XMLHttpRequest" },
              credentials: "same-origin"
            });

            if (!verification.ok) {
              throw new Error("Verification request failed: HTTP " + verification.status);
            }

            const verified = await verification.json();
            for (const key of Object.keys(verificationTotals)) {
              verificationTotals[key] += Number(verified[key] || 0);
            }

            offset = Number(verified.offset);
            verificationRemaining = Number(verified.remaining);

            update(
              `Verification: ${verificationTotals.checked} checked, ` +
              `${verificationTotals.verified} verified, ` +
              `${verificationTotals.promoted} promoted. ` +
              `${verificationRemaining} employers remain.`,
              verificationRemaining === 0 ? 99 :
                Math.min(98, 90 + Math.floor(8 * offset /
                  Math.max(1, offset + verificationRemaining)))
            );

            if (verified.complete || verificationRemaining === 0) break;
            if (!Number.isInteger(offset) || offset <= 0) {
              throw new Error("Verification stopped because the batch offset was invalid.");
            }
          }

          update(
            `Complete. ${totalProcessed} researched, ${totalFound} ATS boards found. ` +
            `Feeds: ${verificationTotals.verified} verified, ` +
            `${verificationTotals.promoted} added to scanning, ` +
            `${verificationTotals.already_active} already active, ` +
            `${verificationTotals.failed} failed, ` +
            `${verificationTotals.skipped} skipped. Reload to see updated records.`,
            100
          );
        } else {
          update(
            `Research complete. ${totalProcessed} inspected, ${totalFound} ATS boards found. ` +
            `Verification form was unavailable.`,
            100
          );
        }
        button.textContent = "Complete. Refreshing...";
        setTimeout(() => window.location.reload(), 1800);

      } catch (error) {
        update("Stopped: " + error.message + ". You can safely retry.", 0);
        button.textContent = originalText;
        console.error("Employer research runner:", error);

      } finally {
        button.disabled = false;
        button.removeAttribute("aria-busy");
      }
    }

    button.addEventListener("click", event => {
      event.preventDefault();
      run();
    });
  }

  document.addEventListener("DOMContentLoaded", initializeResearchRunner);
})();
