"use strict";
const language = document.getElementById("login-language");
const out = document.getElementById("login-error");
language.value = OperisLocale.read();
OperisLocale.set(language.value);
language.addEventListener("change", () => {
  OperisLocale.set(language.value);
  out.textContent = "";
});
document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.currentTarget,
    b = f.querySelector("button");
  b.disabled = true;
  out.textContent = "";
  try {
    const r = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Operis-Request": "1" },
      body: JSON.stringify(Object.fromEntries(new FormData(f))),
      credentials: "same-origin",
      cache: "no-store",
    });
    const data = await r.json();
    if (r.ok) {
      location.replace("/");
      return;
    }
    out.textContent = L(data.error || "Connexion impossible.");
  } catch {
    out.textContent = L("Problème de connexion. Réessayer.");
  } finally {
    f.elements.password.value = "";
    f.elements.password.focus();
    b.disabled = false;
  }
});
