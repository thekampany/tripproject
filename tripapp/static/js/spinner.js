document.addEventListener("DOMContentLoaded", function () {
    const spinner = document.getElementById("loading-spinner");
    if (!spinner) return;
    spinner.classList.remove("active");

    // Links
    document.addEventListener("click", function (e) {
        const a = e.target.closest("a[href]");
        if (!a) return;
        if (e.defaultPrevented || e.button !== 0) return;
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        if (a.target === "_blank" || a.hasAttribute("download")) return;
        if (a.origin !== location.origin) return;
        if (a.pathname === location.pathname && a.search === location.search) return;
        spinner.classList.add("active");
    });

    document.addEventListener("submit", function (e) {
        if (!e.defaultPrevented) spinner.classList.add("active");
    });
});

window.addEventListener("pageshow", function () {
    const spinner = document.getElementById("loading-spinner");
    if (spinner) spinner.classList.remove("active");
});
