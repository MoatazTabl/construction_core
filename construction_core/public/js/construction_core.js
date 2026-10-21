(() => {
    const icon_url = "/assets/construction_core/images/malek-icon.webp";
    const icon_selector = 'link[rel="icon"], link[rel="shortcut icon"]';
    let original_icons = null;

    // Print is a shared Page; resolve its document and repair old Printing bookmarks.
    const shell_for_route = frappe.ui.Sidebar.prototype.shell_for_route;
    frappe.ui.Sidebar.prototype.shell_for_route = function (route) {
        const shell = frappe.router.current_shell || this.current_module;
        if (route[0] === "print" && route.length > 2) {
            if (this.app_for_sidebar(shell) === "construction_core") {
                return shell_for_route.call(this, ["Form", ...route.slice(1)]);
            }
            if (!shell || shell === this.canonical_shell_for(route)) {
                // Only use a Construction sidebar present in this user's permitted boot data.
                const construction = this.get_modules_linking(route[1], "DocType")
                    .find((module) => this.app_for_sidebar(module) === "construction_core");
                if (construction) return construction;
            }
        }
        return shell_for_route.call(this, route);
    };

    function update_branding() {
        const route = frappe.get_route() || [];
        const active = route[0] !== "desktop" &&
            frappe.app?.sidebar?.get_sidebar_app()?.app_name === "construction_core";
        document.documentElement.classList.toggle("construction-theme", active);
        document.documentElement.classList.toggle("construction-home", active &&
            route[0] === "Workspaces" && route[1] === "Construction Management");

        if (active) {
            // The current sidebar template renders raw labels; keep its routing attributes intact.
            document.querySelectorAll(".body-sidebar .sidebar-item-container > .standard-sidebar-item .sidebar-item-label")
                .forEach((label) => {
                    const source = label.closest("[item-name]").getAttribute("item-name");
                    label.textContent = __(source);
                    const anchor = label.closest(".item-anchor");
                    if (anchor?.hasAttribute("aria-label")) anchor.setAttribute("aria-label", __(source));
                });
        }

        if (active && original_icons === null) {
            original_icons = [...document.querySelectorAll(icon_selector)];
            original_icons.forEach((icon) => icon.remove());
            const icon = document.createElement("link");
            icon.rel = "icon";
            icon.type = "image/webp";
            icon.href = icon_url;
            icon.dataset.constructionIcon = "true";
            document.head.append(icon);
        } else if (!active && original_icons !== null) {
            document.querySelector('[data-construction-icon]')?.remove();
            original_icons.forEach((icon) => document.head.append(icon));
            original_icons = null;
        }
    }

    // Sidebar setup announces itself before updating its app identity.
    const schedule_update = () => requestAnimationFrame(update_branding);
    $(document).on("app_ready sidebar_setup", schedule_update);
    frappe.router.on("change", schedule_update);
    if (frappe.app?.sidebar) schedule_update();
})();
