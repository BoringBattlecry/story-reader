/* Story Reader: unlocks password-protected (encrypted) reading pages.
   The page holds only AES-256-GCM ciphertext in <script type="application/json" id="locked-payload">.
   Key: PBKDF2-SHA256(password, salt, iter) -> AES-256-GCM. Decryption happens in the browser only.
   The password is remembered for the browser session in sessionStorage["story-reader.guardbro-pass"]. */
(function () {
  "use strict";

  var PASS_KEY = "story-reader.guardbro-pass";
  var payloadEl = document.getElementById("locked-payload");
  var gate = document.getElementById("locked-gate");
  var form = document.getElementById("locked-form");
  var input = document.getElementById("locked-password");
  var button = document.getElementById("locked-submit");
  var errorEl = document.getElementById("locked-error");
  var content = document.getElementById("locked-content");
  if (!payloadEl || !gate || !form || !input || !content) return;

  var payload;
  try {
    payload = JSON.parse(payloadEl.textContent);
  } catch (e) {
    showError("This page's locked content could not be read.");
    return;
  }

  function showError(message) {
    if (!errorEl) return;
    errorEl.textContent = message;
    errorEl.hidden = false;
  }

  function clearError() {
    if (!errorEl) return;
    errorEl.textContent = "";
    errorEl.hidden = true;
  }

  function sessionGet() {
    try { return sessionStorage.getItem(PASS_KEY); } catch (e) { return null; }
  }

  function sessionSet(value) {
    try { sessionStorage.setItem(PASS_KEY, value); } catch (e) {}
  }

  function sessionClear() {
    try { sessionStorage.removeItem(PASS_KEY); } catch (e) {}
  }

  function fromBase64(text) {
    var binary = atob(text);
    var bytes = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return bytes;
  }

  function decrypt(password) {
    var subtle = window.crypto && window.crypto.subtle;
    if (!subtle) return Promise.reject(new Error("unsupported"));
    var encoder = new TextEncoder();
    return subtle.importKey("raw", encoder.encode(password), "PBKDF2", false, ["deriveKey"]).then(function (baseKey) {
      return subtle.deriveKey(
        { name: "PBKDF2", salt: fromBase64(payload.salt), iterations: payload.iter, hash: "SHA-256" },
        baseKey,
        { name: "AES-GCM", length: 256 },
        false,
        ["decrypt"]
      );
    }).then(function (key) {
      return subtle.decrypt({ name: "AES-GCM", iv: fromBase64(payload.iv) }, key, fromBase64(payload.ct));
    }).then(function (plain) {
      return new TextDecoder("utf-8").decode(plain);
    });
  }

  function reveal(html) {
    content.innerHTML = html;
    content.hidden = false;
    gate.hidden = true;
    payloadEl.textContent = "";
    input.value = "";
  }

  function attempt(password, automatic) {
    if (button) button.disabled = true;
    clearError();
    return decrypt(password).then(function (html) {
      sessionSet(password);
      reveal(html);
      return true;
    }).catch(function (err) {
      if (err && err.message === "unsupported") {
        showError("This browser can't unlock the page. Please use a current browser over https.");
      } else if (automatic) {
        sessionClear();
      } else {
        showError("That password didn't work. Please check it and try again.");
        input.select();
      }
      return false;
    }).then(function (ok) {
      if (button) button.disabled = false;
      if (!ok && !automatic) input.focus();
      return ok;
    });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var password = input.value;
    if (!password) {
      showError("Please enter the password.");
      input.focus();
      return;
    }
    attempt(password, false);
  });

  var remembered = sessionGet();
  if (remembered) {
    attempt(remembered, true);
  }
})();
