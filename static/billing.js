'use strict';

const statusLabel = document.querySelector('#billing-status');
const errorLabel = document.querySelector('#billing-error');
const checkoutForm = document.querySelector('#checkout-form');
const portalButton = document.querySelector('#portal');

async function billingRequest(path, options = {}) {
  const response = await fetch(`/api/billing/${path}`, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...options.headers },
    ...options,
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail || 'Billing request failed');
  return result;
}

async function loadStatus() {
  try {
    const status = await billingRequest('status');
    statusLabel.textContent = status.enabled
      ? `Test billing enabled. Active subscriptions: ${status.subscriptions.length}.`
      : 'Billing is disabled. No charges can be made.';
    checkoutForm.querySelector('button').disabled = !status.enabled;
    portalButton.disabled = !status.enabled || !status.has_customer;
  } catch (error) {
    statusLabel.textContent = 'Billing status is unavailable.';
    errorLabel.textContent = error.message;
  }
}

checkoutForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  errorLabel.textContent = '';
  try {
    const result = await billingRequest('checkout', {
      method: 'POST',
      body: JSON.stringify({
        plan: document.querySelector('#plan').value,
        interval: document.querySelector('#interval').value,
      }),
    });
    window.location.assign(result.url);
  } catch (error) {
    errorLabel.textContent = error.message;
  }
});

portalButton.addEventListener('click', async () => {
  errorLabel.textContent = '';
  try {
    const result = await billingRequest('portal', { method: 'POST', body: '{}' });
    window.location.assign(result.url);
  } catch (error) {
    errorLabel.textContent = error.message;
  }
});

loadStatus();
