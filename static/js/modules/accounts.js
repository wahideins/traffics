// Halaman admin: tambah akun dan ubah sandi (JSON via postForm).
import { postForm } from "../api.js";
import { qs, qsa } from "../utils/dom.js";

function showErrors(form, errors = {}) {
  qsa("[data-error-for]", form).forEach((el) => (el.textContent = errors[el.dataset.errorFor] || ""));
}

function say(el, text, kind = "info") {
  el.textContent = text;
  el.className = `form-status form-status--${kind}`;
}

export function initAccounts(root) {
  const form = qs("[data-account-form]", root);
  if (form) {
    const status = qs("[data-account-status]", form);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      showErrors(form);
      say(status, "Menyimpan…");
      const res = await postForm(form.action, new FormData(form));
      if (res.ok) {
        say(status, res.data.message || "Akun dibuat.", "ok");
        setTimeout(() => location.reload(), 600);
        return;
      }
      showErrors(form, res.data.errors);
      say(status, res.data.message || `Gagal (HTTP ${res.status}).`, "error");
    });
  }

  const dialog = qs("[data-account-dialog]", root);
  if (!dialog) return;
  const pwForm = qs("[data-account-password-form]", dialog);
  const status = qs("[data-ap-status]", dialog);
  let url = "";

  root.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-account-password]");
    if (!btn) return;
    url = btn.dataset.url;
    qs("[data-ap-title]", dialog).textContent = `Ubah sandi ${btn.dataset.name}`;
    pwForm.reset();
    showErrors(pwForm);
    say(status, "");
    dialog.showModal();
    qs("input[name=password]", pwForm).focus();
  });
  qsa("[data-ap-close]", dialog).forEach((b) => b.addEventListener("click", () => dialog.close()));
  pwForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    showErrors(pwForm);
    say(status, "Menyimpan…");
    const res = await postForm(url, new FormData(pwForm));
    if (res.ok) {
      say(status, res.data.message || "Sandi diubah.", "ok");
      setTimeout(() => dialog.close(), 700);
      return;
    }
    showErrors(pwForm, res.data.errors);
    say(status, res.data.message || `Gagal (HTTP ${res.status}).`, "error");
  });
}
