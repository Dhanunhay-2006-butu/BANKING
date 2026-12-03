(() => {
    const loaderId = 'global-loader';
    const formStates = new WeakMap();
    const lockedForms = new Set();
    let activeFormState = null;
    let navigationPending = false;
    let fallbackTimer;

    function getLoader() {
        let loader = document.getElementById(loaderId);
        if (loader) return loader;

        loader = document.createElement('div');
        loader.id = loaderId;
        loader.setAttribute('role', 'status');
        loader.setAttribute('aria-label', 'Loading');
        loader.setAttribute('aria-live', 'polite');
        loader.setAttribute('aria-hidden', 'true');
        loader.innerHTML = `
            <div class="global-loader-panel">
                <span class="global-loader-spinner" aria-hidden="true"></span>
                <span class="global-loader-label" data-loader-label>Loading...</span>
                <span class="global-loader-detail">SecureBank is processing your request.</span>
            </div>`;
        document.body.append(loader);
        return loader;
    }

    function showLoader(label) {
        const loader = getLoader();
        loader.querySelector('[data-loader-label]').textContent = label || 'Loading...';
        loader.classList.add('is-visible');
        loader.setAttribute('aria-hidden', 'false');
        document.body.setAttribute('aria-busy', 'true');
        document.documentElement.setAttribute('aria-busy', 'true');
        clearTimeout(fallbackTimer);
        fallbackTimer = setTimeout(clearLoader, 30000);
    }

    function restoreFormState() {
        if (!activeFormState) return;
        const { form, controls, submitter, hiddenSubmitter } = activeFormState;
        for (const state of controls) {
            state.control.disabled = state.disabled;
            if (state.control === submitter && state.children) {
                state.control.replaceChildren(...state.children.map((child) => child.cloneNode(true)));
            } else if (state.control === submitter && state.value !== undefined) {
                state.control.value = state.value;
            }
            state.control.removeAttribute('aria-busy');
        }
        form.removeAttribute('aria-busy');
        lockedForms.delete(form);
        hiddenSubmitter?.remove();
        activeFormState = null;
    }

    function clearLoader() {
        clearTimeout(fallbackTimer);
        const loader = document.getElementById(loaderId);
        loader?.classList.remove('is-visible');
        loader?.setAttribute('aria-hidden', 'true');
        document.body?.removeAttribute('aria-busy');
        document.documentElement.removeAttribute('aria-busy');
        restoreFormState();
        navigationPending = false;
    }

    function formControls(form) {
        return Array.from(form.querySelectorAll('button[type="submit"], button:not([type]), input[type="submit"], input[type="image"]'));
    }

    function actionLabel(submitter) {
        const label = submitter instanceof HTMLInputElement ? submitter.value : submitter?.textContent || '';
        const normalized = label.trim().toLowerCase();
        if (/log\s*in|sign\s*in/.test(normalized)) return 'Logging in...';
        if (/register|sign\s*up|create\s+account/.test(normalized)) return 'Creating account...';
        if (/transfer/.test(normalized)) return 'Processing transfer...';
        if (/deposit/.test(normalized)) return 'Processing deposit...';
        if (/withdraw/.test(normalized)) return 'Processing withdrawal...';
        if (/password/.test(normalized)) return 'Updating password...';
        if (/save|update|profile|edit/.test(normalized)) return 'Saving changes...';
        return 'Submitting...';
    }

    function setSubmitterBusy(submitter, label) {
        if (submitter instanceof HTMLInputElement) {
            submitter.value = label;
            return;
        }
        const spinner = document.createElement('span');
        spinner.className = 'global-loader-button-spinner';
        spinner.setAttribute('aria-hidden', 'true');
        const text = document.createElement('span');
        text.textContent = label;
        submitter.replaceChildren(spinner, text);
    }

    document.addEventListener('submit', (event) => {
        const form = event.target;
        if (!(form instanceof HTMLFormElement)) return;
        const submitter = event.submitter || formControls(form).find((control) => !control.disabled);
        const controls = formControls(form);
        formStates.set(event, {
            form,
            submitter,
            controls: controls.map((control) => ({
                control,
                disabled: control.disabled,
                children: control === submitter && control instanceof HTMLButtonElement
                    ? Array.from(control.childNodes).map((child) => child.cloneNode(true))
                    : undefined,
                value: control === submitter && control instanceof HTMLInputElement ? control.value : undefined
            }))
        });
    }, true);

    document.addEventListener('submit', (event) => {
        const form = event.target;
        if (!(form instanceof HTMLFormElement) || event.defaultPrevented) return;
        if (form.dataset.noLoader !== undefined || form.method.toLowerCase() === 'dialog') return;
        if (form.target && form.target.toLowerCase() !== '_self') return;
        if (lockedForms.has(form)) {
            event.preventDefault();
            return;
        }

        const state = formStates.get(event);
        if (!state) return;
        const { submitter, controls } = state;
        if (submitter?.dataset.noLoader !== undefined) return;
        const processingLabel = actionLabel(submitter);

        let hiddenSubmitter;
        if (submitter?.name && !controls.find((item) => item.control === submitter)?.disabled) {
            hiddenSubmitter = document.createElement('input');
            hiddenSubmitter.type = 'hidden';
            hiddenSubmitter.name = submitter.name;
            hiddenSubmitter.value = submitter.value || '';
            hiddenSubmitter.dataset.globalLoaderSubmitter = 'true';
            form.append(hiddenSubmitter);
        }

        lockedForms.add(form);
        activeFormState = { ...state, hiddenSubmitter };
        for (const item of controls) {
            item.control.disabled = true;
            item.control.setAttribute('aria-busy', 'true');
        }
        if (submitter) setSubmitterBusy(submitter, processingLabel);
        form.setAttribute('aria-busy', 'true');
        showLoader(processingLabel);
    });

    document.addEventListener('click', (event) => {
        if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        const link = event.target instanceof Element ? event.target.closest('a[href]') : null;
        if (!link || link.dataset.noLoader !== undefined || link.dataset.loader === 'false') return;
        if (link.hasAttribute('download') || link.target && link.target.toLowerCase() !== '_self') return;
        if (link.hasAttribute('data-bs-toggle') || link.hasAttribute('data-toggle')) return;

        const href = link.getAttribute('href')?.trim() || '';
        if (!href || href.startsWith('#') || /^(javascript:|mailto:|tel:)/i.test(href)) return;
        if (navigationPending) {
            event.preventDefault();
            return;
        }

        navigationPending = true;
        showLoader('Loading...');
    });

    window.addEventListener('pageshow', clearLoader);
})();
