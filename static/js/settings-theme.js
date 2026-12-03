(() => {
    const form = document.querySelector('[data-theme-form]');
    if (!form) return;

    const themeOptions = form.querySelector('fieldset');
    const status = form.querySelector('[data-theme-status]');
    let savedTheme = document.body.dataset.theme === 'dark' ? 'dark' : 'light';

    const applyTheme = (theme) => {
        document.documentElement.dataset.theme = theme;
        document.body.dataset.theme = theme;
    };

    applyTheme(savedTheme);

    form.addEventListener('change', async (event) => {
        const selectedOption = event.target;
        if (!selectedOption.matches('input[name="theme"]') || !selectedOption.checked) return;

        const selectedTheme = selectedOption.value;
        if (!['light', 'dark'].includes(selectedTheme) || selectedTheme === savedTheme) return;

        const formData = new FormData(form);
        applyTheme(selectedTheme);
        themeOptions.disabled = true;
        status.textContent = 'Saving theme preference...';

        try {
            const response = await fetch(form.action, {
                method: 'POST',
                body: formData,
                credentials: 'same-origin',
                headers: { 'X-Requested-With': 'XMLHttpRequest' }
            });
            const result = await response.json();
            if (!response.ok || !result.success || result.theme !== selectedTheme) {
                throw new Error(result.message || 'The theme could not be saved.');
            }

            savedTheme = result.theme;
            status.textContent = `Saved. ${savedTheme === 'dark' ? 'Dark' : 'Light'} mode is active across SecureBank.`;
        } catch (error) {
            applyTheme(savedTheme);
            const savedOption = form.querySelector(`input[name="theme"][value="${savedTheme}"]`);
            if (savedOption) savedOption.checked = true;
            status.textContent = error.message || 'The theme could not be saved. Please try again.';
        } finally {
            themeOptions.disabled = false;
        }
    });
})();
