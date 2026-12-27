/* TheoSeeker Settings page: dynamic model-family form.
 *
 * The catalog arrives as JSON in the form's data-catalog attribute (see
 * config/models.yaml). Selecting a family refreshes:
 *   - the model datalist (catalog models for that family),
 *   - the default base URL (protocol-aware: DeepSeek switches between its
 *     OpenAI endpoint and its Anthropic endpoint when the dialect changes),
 *   - the "known model" hint.
 * "Test connection" posts the *form's current values* to the probe endpoint
 * so the user can validate before saving. No key ever leaves the page except
 * in that probe / the save post.
 */
(function () {
  "use strict";

  const form = document.getElementById("llm-form");
  if (!form) return;

  const catalog = JSON.parse(form.dataset.catalog || "{}");
  const initial = {
    family: form.dataset.currentFamily,
    protocol: form.dataset.currentProtocol,
    model: form.dataset.currentModel,
    baseUrl: form.dataset.currentBaseUrl,
  };

  const familySel = document.getElementById("family");
  const protocolSel = document.getElementById("protocol");
  const modelInput = document.getElementById("model");
  const modelList = document.getElementById("model-options");
  const modelStatus = document.getElementById("model-status");
  const baseUrlInput = document.getElementById("base_url");
  const baseUrlHint = document.getElementById("base-url-default");
  const testBtn = document.getElementById("test-connection-btn");
  const testResult = document.getElementById("test-result");

  let touched = {
    model: !!initial.model,
    baseUrl: !!initial.baseUrl,
  };
  modelInput.addEventListener("input", () => (touched.model = true));
  baseUrlInput.addEventListener("input", () => (touched.baseUrl = true));

  function familyData(key) {
    return catalog[key] || { models: [], base_url: "", anthropic_base_url: "", protocol: "openai" };
  }

  function resolvedProtocol() {
    const explicit = protocolSel.value;
    return explicit || familyData(familySel.value).protocol || "openai";
  }

  function familyDefaultBaseUrl() {
    const fam = familyData(familySel.value);
    const protocol = resolvedProtocol();
    if (protocol === "anthropic" && fam.anthropic_base_url) return fam.anthropic_base_url;
    return fam.base_url || "";
  }

  function refreshModels() {
    const fam = familyData(familySel.value);
    modelList.innerHTML = "";
    fam.models.forEach(function (m) {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.label = m.name + (m.status && m.status !== "current" ? " (" + m.status + ")" : "");
      modelList.appendChild(opt);
    });
  }

  function refreshModelStatus() {
    const fam = familyData(familySel.value);
    const value = modelInput.value.trim();
    if (!value) {
      modelStatus.textContent = fam.models.length
        ? "Leave empty to use the family's first catalog model."
        : "Type any model ID your endpoint accepts.";
      return;
    }
    const known = fam.models.some(function (m) {
      return m.id === value;
    });
    if (known) {
      modelStatus.textContent = "✔ catalogued model";
      modelStatus.className = "hint hint-ok";
    } else if (fam.models.length) {
      modelStatus.textContent =
        "Not in the catalog — fine if your endpoint accepts it (verify with Test connection).";
      modelStatus.className = "hint";
    } else {
      modelStatus.textContent = "Custom model ID — verify with Test connection.";
      modelStatus.className = "hint";
    }
  }

  function refreshBaseUrlHint() {
    const def = familyDefaultBaseUrl();
    baseUrlHint.textContent = def
      ? "Family default for this protocol: " + def
      : "No default for this family: the base URL is required.";
  }

  function onFamilyChange() {
    refreshModels();
    if (!touched.model) {
      const fam = familyData(familySel.value);
      modelInput.value = fam.models.length ? fam.models[0].id : "";
    }
    if (!touched.baseUrl) {
      baseUrlInput.value = familyDefaultBaseUrl();
    }
    refreshModelStatus();
    refreshBaseUrlHint();
  }

  function onProtocolChange() {
    if (!touched.baseUrl) {
      baseUrlInput.value = familyDefaultBaseUrl();
    }
    refreshBaseUrlHint();
  }

  familySel.addEventListener("change", function () {
    touched.model = false;
    touched.baseUrl = false;
    onFamilyChange();
  });
  protocolSel.addEventListener("change", onProtocolChange);
  modelInput.addEventListener("input", refreshModelStatus);

  testBtn.addEventListener("click", function () {
    testResult.textContent = "Testing…";
    testResult.className = "test-result testing";

    const body = new URLSearchParams();
    body.set("family", familySel.value);
    body.set("protocol", protocolSel.value);
    body.set("model", modelInput.value);
    body.set("base_url", baseUrlInput.value);
    body.set("api_key", document.getElementById("api_key").value);

    fetch("/api/llm/test-connection", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: body.toString(),
    })
      .then(function (r) {
        return r.json();
      })
      .then(function (data) {
        testResult.textContent = data.ok ? "✓ " + data.message : "✗ " + data.message;
        testResult.className = "test-result " + (data.ok ? "ok" : "fail");
      })
      .catch(function (err) {
        testResult.textContent = "✗ request failed: " + err;
        testResult.className = "test-result fail";
      });
  });

  // initial paint
  refreshModels();
  if (!modelInput.value) {
    const fam = familyData(familySel.value);
    if (fam.models.length) modelInput.value = fam.models[0].id;
  }
  if (!baseUrlInput.value) {
    baseUrlInput.value = familyDefaultBaseUrl();
  }
  refreshModelStatus();
  refreshBaseUrlHint();
})();
