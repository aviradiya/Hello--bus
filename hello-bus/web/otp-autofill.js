/* Optional WebOTP helper for the Hello Bus customer website.
 * Call startOtpAutofill(input) only while an OTP challenge is active.
 * This never reads the SMS inbox; the browser mediates one origin-bound code.
 */
(function (root) {
  'use strict';

  function startOtpAutofill(input, options) {
    options = options || {};
    var timeoutMs = Number.isFinite(options.timeoutMs) ? options.timeoutMs : 60000;
    if (!input || !('OTPCredential' in root) || !root.navigator ||
        !root.navigator.credentials || typeof root.navigator.credentials.get !== 'function') {
      return Promise.resolve(false);
    }

    var controller = typeof root.AbortController === 'function'
      ? new root.AbortController() : null;
    var timer = null;
    var request = {
      otp: { transport: ['sms'] }
    };
    if (controller) request.signal = controller.signal;

    var timeout = new Promise(function (resolve) {
      timer = root.setTimeout(function () {
        if (controller) controller.abort();
        resolve(false);
      }, timeoutMs);
    });

    var credential = root.navigator.credentials.get(request).then(function (result) {
      if (!result || typeof result.code !== 'string' || !/^\\d{6}$/.test(result.code)) {
        return false;
      }
      input.value = result.code;
      input.dispatchEvent(new Event('input', { bubbles: true }));
      return true;
    }).catch(function () {
      return false;
    });

    return Promise.race([credential, timeout]).then(function (filled) {
      if (timer !== null) root.clearTimeout(timer);
      return filled;
    });
  }

  root.HelloBusOtpAutofill = Object.freeze({
    start: startOtpAutofill
  });
}(typeof window !== 'undefined' ? window : this));
