document.addEventListener('DOMContentLoaded', function () {
    const formatMoney = amount => new Intl.NumberFormat('en-IN', {
        style: 'currency',
        currency: 'INR',
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    }).format(amount);

    document.querySelectorAll('[data-transaction-form]').forEach(form => {
        const transactionType = form.dataset.transactionForm;
        const dialog = document.getElementById(`${transactionType}-confirmation`);
        const amountInput = form.querySelector(`#${transactionType}-amount`);
        const balance = Number(form.dataset.balance) || 0;
        const maxLimit = Number(form.dataset.maxLimit) || 100000;
        const confirmButton = dialog.querySelector('[data-dialog-confirm]');
        const dismissButton = dialog.querySelector('[data-dialog-dismiss]');
        const summary = dialog.querySelector('.transaction-dialog__summary');
        const title = dialog.querySelector('h2');
        const description = dialog.querySelector('[data-dialog-description]');

        const setSummary = (key, value) => {
            const row = dialog.querySelector(`[data-summary-row="${key}"]`);
            if (row) row.querySelector(`[data-summary="${key}"]`).textContent = value;
        };

        const showError = message => {
            dialog.dataset.mode = 'error';
            title.textContent = 'Check transaction details';
            description.textContent = message;
            summary.hidden = true;
            confirmButton.hidden = true;
            dismissButton.textContent = 'Close';
            dialog.showModal();
        };

        const showConfirmation = amount => {
            dialog.dataset.mode = 'confirm';
            summary.hidden = false;
            confirmButton.hidden = false;
            dismissButton.textContent = 'Go back';
            setSummary('amount', formatMoney(amount));
            setSummary('remaining', formatMoney(balance - amount));

            if (transactionType === 'withdraw') {
                const method = form.querySelector('input[name="method"]:checked').value;
                const destination = form.querySelector('#dest-account').value.trim();
                const methodLabels = {
                    bank: 'Bank transfer',
                    atm: 'ATM withdrawal',
                    cash: 'Cash withdrawal',
                    other: 'Other'
                };
                title.textContent = 'Confirm withdrawal';
                description.textContent = 'Review the withdrawal details before submitting your request.';
                setSummary('method', methodLabels[method] || 'Other');
                setSummary('destination', destination ? `**** ${destination.slice(-4)}` : 'Not provided');
            } else {
                const recipient = form.querySelector('#recipient-name').value.trim();
                const accountNumber = form.querySelector('#recipient-account').value.trim();
                title.textContent = 'Confirm transfer';
                description.textContent = 'Confirm the recipient and amount before sending this transfer.';
                setSummary('recipient', recipient);
                setSummary('account', accountNumber.length > 4 ? `**** ${accountNumber.slice(-4)}` : accountNumber);
            }

            dialog.showModal();
        };

        if (transactionType === 'withdraw') {
            const updateWithdrawalSummary = () => {
                const amount = Number(amountInput.value) || 0;
                const amountSummary = document.getElementById('withdraw-summary-amount');
                const remainingSummary = document.getElementById('remaining-balance-amount');
                amountSummary.textContent = amount.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
                remainingSummary.textContent = Math.max(balance - amount, 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
            };

            amountInput.addEventListener('input', updateWithdrawalSummary);
            form.addEventListener('reset', () => window.setTimeout(updateWithdrawalSummary, 0));
            form.querySelectorAll('.quick-btn').forEach(button => {
                button.addEventListener('click', () => {
                    amountInput.value = button.dataset.amount;
                    amountInput.dispatchEvent(new Event('input', { bubbles: true }));
                });
            });
        }

        form.addEventListener('submit', function (event) {
            if (form.dataset.confirmed === 'true') {
                delete form.dataset.confirmed;
                return;
            }

            event.preventDefault();
            const amount = Number(amountInput.value);

            if (!Number.isFinite(amount) || amount <= 0) {
                showError('Enter an amount greater than zero.');
                return;
            }
            if (amount > maxLimit) {
                showError(`The maximum transaction limit is ${formatMoney(maxLimit)}.`);
                return;
            }
            if (amount > balance) {
                showError('The amount is greater than your available balance.');
                return;
            }

            if (transactionType === 'withdraw') {
                const destination = form.querySelector('#dest-account').value.trim();
                const confirmedDestination = form.querySelector('#confirm-account').value.trim();
                if ((destination || confirmedDestination) && destination !== confirmedDestination) {
                    showError('The destination account numbers do not match.');
                    return;
                }
            } else {
                const recipientAccount = form.querySelector('#recipient-account').value.trim();
                const recipientName = form.querySelector('#recipient-name').value.trim();
                if (!recipientAccount || !recipientName) {
                    showError('Enter both the recipient account number and recipient name.');
                    return;
                }
                if (recipientAccount === form.dataset.sourceAccount.trim()) {
                    showError('You cannot transfer money to your own account.');
                    return;
                }
            }

            showConfirmation(amount);
        });

        dismissButton.addEventListener('click', () => dialog.close());
        confirmButton.addEventListener('click', () => {
            form.dataset.confirmed = 'true';
            dialog.close();
            form.requestSubmit();
        });
        dialog.addEventListener('click', event => {
            if (event.target === dialog) dialog.close();
        });
    });
});