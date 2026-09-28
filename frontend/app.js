/* VertiBottle dashboard — vanilla JS single-page app.
   Views: overview, per-site dashboard, alerts, USSD simulator, admin.
   Polls the API every POLL_MS (SRS 2.1 step 10: ~30 s). */

"use strict";

const POLL_MS = 30000;
const API = "/api/v1";

/* ---------------- i18n ---------------- */

const STR = {
  en: {
    login_sub: "Hydroponic farm monitoring",
    try_role: "Choose a demo account to explore", logout: "Log out",
    login_hint: "Or explore the demo: pick a role below to sign in as that user.",
    username: "Username", password: "Password", sign_in: "Sign in",
    profile: "Your profile", pf_details: "Details", pf_name: "Name", pf_email: "E-mail",
    pf_lang: "Language", pf_quiet: "Quiet hours (no SMS or e-mail for warnings)", pf_from: "from", pf_to: "to",
    pf_saved: "Saved.", pf_password: "Change password", pf_current: "Current password",
    pf_new: "New password (8+ characters)", pf_sessions: "Signed-in devices", pf_this: "this device",
    pf_signout: "Sign out", pf_none: "none",
    pf_tokens: "API tokens", pf_token_name: "Token name", pf_token_new: "Create token",
    pf_token_shown: "Your new API token (shown once):", pf_expires: "expires {d}", pf_never: "never expires",
    chip_school: "School operator", chip_cb: "CB operator", chip_coord: "Coordinator",
    chip_agro: "Agronomist", chip_admin: "Administrator",
    banner_alert: "Alert at {site}: {param} is {val}, outside the target band {band}. Action is needed.",
    admin_only: "Admin only.", session_ended: "[session ended]",
    ussd_lang_note: "The phone screen follows the operator's profile language (set via menu option 4), not the dashboard toggle — a CB operator's phone speaks their language regardless of this UI.",
    role: { school_operator: "School operator", cb_operator: "CB operator",
            coordinator: "Coordinator", agronomist: "Agronomist", admin: "Administrator" },
    farm_title: "Live farm",
    farm_all_ok: "All systems running normally — water circulating, sensors reporting.",
    farm_watch: "{param} is drifting — monitoring closely",
    farm_alarm: "{param} out of range — acknowledge the alert to start the fix",
    farm_fixing: "{param}: {action} — value returning to target",
    farm_more: "+{n} more",
    fix_humidity_low: "misting the grow area", fix_humidity_high: "venting excess humidity",
    fix_water_level_low: "refilling the reservoir", fix_water_level_high: "draining excess water",
    fix_ph_low: "dosing pH-up solution", fix_ph_high: "dosing pH-down solution",
    fix_ec_low: "adding nutrient concentrate", fix_ec_high: "diluting with fresh water",
    fix_water_temp_low: "warming the reservoir", fix_water_temp_high: "shading the reservoir",
    fix_air_temp_low: "closing vents to retain heat", fix_air_temp_high: "running the ventilation fan",
    fix_light_low: "removing shade for more light", fix_light_high: "deploying shade cloth",
    twin_title: "Digital twin", twin_live: "live", twin_ok: "All systems nominal — water circulating, sensors reporting.",
    twin_solar: "Solar", twin_batt: "Battery", twin_node: "Node",
    twin_hint: "Drag to orbit · scroll to zoom. Every reading drives the model in real time.",
    twin_nowebgl: "3D view needs WebGL, which this browser has disabled.",
    ussd_pick: "Dial as",
    nav_overview: "Overview", nav_alerts: "Alerts", nav_ussd: "USSD", nav_admin: "Admin",
    overview_title: "Farm sites", overview_sub: "Live status of every bottle farm in the programme",
    off_saved: "No signal: {n} entr(ies) saved on this phone, sent when you are back online.",
    off_sent: "Back online: {n} saved entr(ies) sent.",
    nt_title: "Handover notes", nt_ph: "Note for the next shift…", nt_pin: "Pin", nt_add: "Post", nt_photo: "Photo",
    cmp_title: "Compare sites", cmp_pick: "Compare with…",
    rp_org: "Network report", rp_site: "Site", rp_total: "Total",
    map_title: "Map", map_none: "{n} site(s) have no coordinates yet.",
    school: "School", community: "Community", last_update: "Updated",
    alerts_active: "active alert", alerts_active_pl: "active alerts", no_alerts_site: "All parameters in range",
    back: "Back to overview", target: "Target",
    ribbon_alert: "needs attention", ribbon_watch: "being watched",
    ribbon_fixing: "fix in progress", acknowledge: "Acknowledge",
    acknowledging: "Acknowledging…", banner_open: "Open site", dismiss: "Dismiss",
    alerts_title: "Alerts", alerts_sub: "Active and past alerts across all sites",
    active_section: "Active", history_section: "History",
    col_site: "Site", col_param: "Parameter", col_value: "Value", col_state: "State",
    col_when: "When", col_action: "Action", close: "Close", none_active: "No active alerts. Everything is in range.",
    ussd_title: "USSD simulator", ussd_sub: "The feature-phone experience, no telecom required",
    ussd_hint_title: "How to use it",
    ussd_hint: "Pick an operator above, then Dial as they would on a feature phone. Any registered operator's number works if you type it in.",
    ussd_hint2: "Menu: 1 today's reading · 2 current alerts · 3 acknowledge (dial, 3, then the alert number — three presses) · 4 language · 0 exit.",
    dial: "Dial *384#", send: "Send", end_call: "End",
    admin_title: "Administration", admin_sub: "Sites, operators, audit and the notification outbox",
    register_site: "Register a site", site_name: "Site name", location: "Location",
    crop: "Crop", connectivity: "Connectivity", create: "Create site",
    thresholds: "Site thresholds", save: "Save", pick_site: "Site",
    th_custom: "Custom for this site", th_reset: "Reset", th_crop_default: "Crop default",
    nav_analytics: "Analytics", an_title: "Alert analytics", an_sub: "Last 30 days, per site",
    an_site: "Site", an_alerts: "Alerts", an_acked: "Acknowledged", an_mtta: "Avg. time to acknowledge",
    an_mttr: "Avg. time to resolve", an_none: "No alerts in the last 30 days.", an_min: "min",
    trend_warn: "Heading out of range in ~{h} h",
    sr_title: "Season by crop", sr_open: "Season by crop", sr_days: "Last {n} days", sr_crop: "Crop", sr_seeds: "Seeds", sr_germ: "Came up", sr_plants: "Planted", sr_alive: "Survived", sr_kg: "Harvested", sr_gpp: "g per plant", sr_sold: "Sold", sr_rev: "Revenue", sr_price: "XAF per kg", sr_none: "Nothing recorded in this period.",
    rp_title: "Monthly report", rp_open: "Monthly report", rp_print: "Print", rp_csv: "Download CSV",
    rp_alerts: "Alerts raised", rp_harvest: "Harvested", rp_readings: "Readings",
    wx_title: "Weather", wx_heat: "Heat warning {d}: {v} °C — shade and check water temperature",
    wx_rain: "Heavy rain {d}: {v} mm — protect outdoor equipment",
    fin_title: "Money (last 90 days)", fin_rev: "Sales", fin_cost: "Costs", fin_profit: "Profit",
    fin_sale: "Record sale", fin_spend: "Record cost", fin_amount: "Amount (XAF)", fin_buyer: "Buyer",
    fin_cat: { nutrients: "Nutrients", seeds: "Seeds", equipment: "Equipment", labour: "Labour", power: "Power", other: "Other" },
    act_title: "Equipment", act_on: "On", act_off: "Off", act_pending: "switching…",
    act_turn_on: "Turn on", act_turn_off: "Turn off", act_sched: "scheduled {a}–{b}",
    act_kind: { pump: "Pump", valve: "Valve", light: "Light", fan: "Fan" },
    act_none: "No equipment connected to this site yet.",
    act_runtime: "{h} h on this week",
    log_stock: "Stock", log_item: "Item", log_qty: "Quantity", log_reorder: "Reorder at",
    log_low: "low", log_restock: "Restock", log_restock_q: "How much was added?",
    log_tasks: "Tasks", log_task: "Task", log_every: "Repeat every (days)", log_done: "Done",
    log_overdue: "overdue", log_due_on: "due {d}",
    log_batches: "Growing now", log_plants: "Plants", log_days: "Days to harvest",
    log_due: "due {d}", log_left: "{n} days left", log_mark_done: "Harvested",
    stage: { seedling: "Seedling", vegetative: "Vegetative", mature: "Mature", ready: "Ready to harvest",
             harvested: "Harvested", failed: "Failed" },
    log_water: "Water", log_litres: "Litres added", log_lpk: "{v} L per kg harvested (30 days)",
    log_past: "Past batches", log_gpp: "{g} g per plant",
    loss_btn: "Plants lost", loss_n: "How many plants were lost?", loss_why: "Why? (optional)", loss_alive: "{p}% alive",
    upk_title: "Equipment upkeep", upk_name: "Item", upk_kind_l: "Type", upk_every: "Service every (days)",
    upk_kind: { pump: "Pump", filter: "Filter", probe: "Probe", solar: "Solar", tank: "Tank", tool: "Tool", other: "Other" },
    upk_due: "Service due since {d}", upk_next: "next service {d}", upk_broken: "Broken: {f}", upk_service: "Serviced", upk_service_q: "What was done?",
    upk_cost_q: "What did it cost in XAF? (leave empty if nothing)", upk_break: "Broken", upk_break_q: "What is wrong?", upk_retire: "Retire", upk_retire_q: "Take this out of use for good?",
    ls_title: "Lessons and visits", ls_topic: "Topic", ls_learners: "Learners", ls_group: "Class or group", ls_n: "{n} learners", rp_lessons: "Lessons held", rp_learners: "Learners",
    wrk_title: "Work log", wrk_who: "Who", wrk_hours: "Hours", wrk_pay: "Paid (XAF)", wrk_job_l: "Job", wrk_sum: "{h} hours in the last 30 days", wrk_perkg: "{v} hours per kg harvested",
    wrk_job: { harvest: "Harvest", planting: "Planting", upkeep: "Upkeep", selling: "Selling", other: "Other" },
    rc_title: "Nutrient recipes", rc_name: "Recipe name", rc_items: "Per 10 L, one per line: product amount unit", rc_items_ph: "Part A 20 ml", rc_save: "Save recipe",
    rc_litres: "Litres to mix", rc_show: "Work out", rc_mix: "Mixed it: log the doses", rc_short: "only {n} in stock", rc_bad: "Line not understood: {l}", rc_delete: "Delete", rc_delete_q: "Delete this recipe?",
    by_title: "Customers this year", by_line: "{n} sale(s) · {kg} kg · {x}", by_last: "last bought {d}", by_open: "{n} order(s) open, {kg} kg",
    ord_title: "Orders", ord_due: "Wanted by", ord_take: "Take order", ord_by: "by {d}", ord_late: "Overdue since {d}",
    ord_ok: "growing crops cover it", ord_short: "growing crops fall {kg} kg short", ord_done: "Delivered", ord_done_q: "Mark as delivered and record the sale?",
    ord_cancel: "Cancel order", ord_cancel_q: "Cancel this order?",
    fc_kg: "about {kg} kg to come",
    hv_waste: "Of which waste (kg)", hv_wasted: "({kg} kg thrown away)", sr_waste: "Waste",
    hv_batch: "From batch", hv_none: "No batch", hv_opt: "{c}, {n} plants, {d}",
    nur_title: "Nursery", nur_seeds: "Seeds", nur_days: "Days to plant out", nur_n: "{n} seeds", nur_up: "{p}% came up", nur_left: "{n} seedlings left",
    nur_ready: "Ready to plant out", nur_due: "Plant out {d}", nur_count: "Count", nur_count_q: "How many seeds have come up?",
    nur_plant: "Plant out", nur_plant_q: "How many seedlings are you planting out?", nur_harvest_q: "Days until harvest?",
    nur_plan: "To sow for orders", nur_sow: "Sow {n} seeds by {d}", nur_sow_unknown: "Sow by {d}", nur_for: "for {b}", nur_late: "late", nur_sow_now: "Sow now", nur_rates: "Germination by crop", nur_discard: "Throw away", nur_discard_q: "Throw away this tray?",
    iss_title: "Pests and disease", iss_name: "Problem", iss_plants: "Plants affected", iss_n: "{n} plant(s)",
    iss_kind: { pest: "Pest", disease: "Disease", deficiency: "Deficiency", damage: "Damage", other: "Other" },
    iss_kind_l: "Type", iss_sev_l: "Severity", iss_sev: { 1: "Mild", 2: "Moderate", 3: "Severe" },
    wh_q: "Days to wait before harvest, from the label (0 if none)", wh_banner: "Sprayed with {t}: do not harvest before {d}", wh_picked: "Picked before the spray was safe. Do not sell or eat it before {d}.",
    iss_treat: "Treat", iss_treat_q: "What was done?", iss_treated: "Treated: {t}", iss_resolve: "Resolved",
    log_title: "Farm log", log_harvests: "Harvests", log_dosings: "Dosing",
    log_crop: "Crop", log_kg: "kg", log_product: "Product", log_amount: "Amount",
    log_add: "Add", log_empty: "Nothing recorded yet.", log_notes: "Notes",
    operators: "Operators", col_user: "User", col_role: "Role", col_contact: "Contact", col_lang: "Lang", col_site2: "Site",
    locked_until: "Locked until", unlock: "Unlock",
    outbox: "Notification outbox", outbox_sub: "Email, SMS and USSD sends are simulated — this is what would have gone out.",
    col_channel: "Channel", col_recipient: "Recipient", col_message: "Message", col_status: "Status",
    audit: "Audit log", audit_sub: "Append-only. Every reading, alert and action.",
    col_battery: "Battery", col_signal: "Signal", col_fw: "Firmware", issue_key: "Issue key", node_label: "Label", lbl_help: "Open this address on a phone to see the site:", lbl_call: "Problem? Call your coordinator.",
    key_confirm: "Issue a new device key for this node? Any existing key stops working immediately.",
    key_shown: "Device key (shown once, copy it onto the node now):",
    audit_csv: "Download CSV (90 days)",
    wh_title: "Webhooks", wh_sub: "Raised alerts are POSTed as signed JSON to these HTTPS URLs.",
    wh_add: "Add webhook", wh_shown: "Signing secret (shown once):", wh_status: "last delivery",
    reset_pw: "Reset password", reset_confirm: "Reset this user's password? They will be signed out everywhere.",
    reset_shown: "Temporary password (give it to the user; they should change it):",
    crops_manage: "Crop profiles", crop_builtin: "built-in", crop_new: "New crop name",
    crop_based_on: "based on", crop_delete_confirm: "Delete this crop profile?",
    sites_manage: "Sites", deactivate: "Deactivate", reactivate: "Reactivate", inactive: "inactive",
    deactivate_confirm: "Deactivate this site? Its open alerts are closed and it stops receiving readings.",
    node_health: "Node health", col_node: "Node", col_seen: "Last seen", online: "online", offline: "offline",
    all_actions: "All actions", all_channels: "All channels",
    param: { ph: "pH", ec: "EC (µS/cm)", water_temp: "Water temp (°C)", air_temp: "Air temp (°C)",
             humidity: "Humidity (%)", water_level: "Water level (cm)", light: "Light (lux)" },
    state: { watch: "Watch", alert_raised: "Alert raised", notification_sent: "Notification sent",
             acknowledged: "Acknowledged", resolved: "Resolved", closed: "Closed" },
    status: { green: "Healthy", amber: "Watch", red: "Alert", offline: "Offline" },
  },
  fr: {
    login_sub: "Suivi des fermes hydroponiques",
    try_role: "Choisissez un compte de démonstration", logout: "Déconnexion",
    login_hint: "Ou explorez la démo : choisissez un rôle ci-dessous pour vous connecter en tant que cet utilisateur.",
    username: "Nom d'utilisateur", password: "Mot de passe", sign_in: "Se connecter",
    profile: "Votre profil", pf_details: "Informations", pf_name: "Nom", pf_email: "E-mail",
    pf_lang: "Langue", pf_quiet: "Heures calmes (pas de SMS ni d'e-mail pour les avertissements)", pf_from: "de", pf_to: "à",
    pf_saved: "Enregistré.", pf_password: "Changer le mot de passe", pf_current: "Mot de passe actuel",
    pf_new: "Nouveau mot de passe (8 caractères min.)", pf_sessions: "Appareils connectés", pf_this: "cet appareil",
    pf_signout: "Déconnecter", pf_none: "aucune",
    pf_tokens: "Jetons d'API", pf_token_name: "Nom du jeton", pf_token_new: "Créer un jeton",
    pf_token_shown: "Votre nouveau jeton d'API (affiché une seule fois) :", pf_expires: "expire le {d}", pf_never: "n'expire jamais",
    chip_school: "Opérateur scolaire", chip_cb: "Opérateur CB", chip_coord: "Coordinateur",
    chip_agro: "Agronome", chip_admin: "Administrateur",
    banner_alert: "Alerte {site} : {param} = {val}, hors de la plage cible {band}. Une intervention est nécessaire.",
    admin_only: "Réservé à l'administrateur.", session_ended: "[session terminée]",
    ussd_lang_note: "L'écran du téléphone suit la langue du profil de l'opérateur (option 4 du menu), pas le sélecteur du tableau de bord — le téléphone d'un opérateur CB parle sa langue quelle que soit cette interface.",
    role: { school_operator: "Opérateur scolaire", cb_operator: "Opérateur CB",
            coordinator: "Coordinateur", agronomist: "Agronome", admin: "Administrateur" },
    farm_title: "Ferme en direct",
    farm_all_ok: "Tous les systèmes fonctionnent — l'eau circule, les capteurs rapportent.",
    farm_watch: "{param} dérive — surveillance renforcée",
    farm_alarm: "{param} hors plage — confirmez l'alerte pour lancer l'intervention",
    farm_fixing: "{param} : {action} — la valeur revient vers la cible",
    farm_more: "+{n} autres",
    fix_humidity_low: "brumisation de la zone de culture", fix_humidity_high: "ventilation de l'humidité",
    fix_water_level_low: "remplissage du réservoir", fix_water_level_high: "vidange du trop-plein",
    fix_ph_low: "dosage de solution pH+", fix_ph_high: "dosage de solution pH-",
    fix_ec_low: "ajout de concentré nutritif", fix_ec_high: "dilution à l'eau claire",
    fix_water_temp_low: "réchauffement du réservoir", fix_water_temp_high: "ombrage du réservoir",
    fix_air_temp_low: "fermeture des aérations", fix_air_temp_high: "ventilation en marche",
    fix_light_low: "retrait de l'ombrage", fix_light_high: "déploiement de la toile d'ombrage",
    twin_title: "Jumeau numérique", twin_live: "en direct", twin_ok: "Tous les systèmes sont nominaux — l'eau circule, les capteurs rapportent.",
    twin_solar: "Solaire", twin_batt: "Batterie", twin_node: "Nœud",
    twin_hint: "Faites glisser pour pivoter · molette pour zoomer. Chaque mesure anime le modèle en temps réel.",
    twin_nowebgl: "La vue 3D nécessite WebGL, désactivé dans ce navigateur.",
    ussd_pick: "Composer en tant que",
    nav_overview: "Vue d'ensemble", nav_alerts: "Alertes", nav_ussd: "USSD", nav_admin: "Admin",
    overview_title: "Sites agricoles", overview_sub: "État en direct de chaque ferme du programme",
    off_saved: "Pas de réseau : {n} saisie(s) gardée(s) sur ce téléphone, envoyée(s) au retour du réseau.",
    off_sent: "Réseau revenu : {n} saisie(s) envoyée(s).",
    nt_title: "Notes de relève", nt_ph: "Note pour l'équipe suivante…", nt_pin: "Épingler", nt_add: "Publier", nt_photo: "Photo",
    cmp_title: "Comparer des sites", cmp_pick: "Comparer avec…",
    rp_org: "Rapport du réseau", rp_site: "Site", rp_total: "Total",
    map_title: "Carte", map_none: "{n} site(s) sans coordonnées pour l'instant.",
    school: "École", community: "Communautaire", last_update: "Mis à jour",
    alerts_active: "alerte active", alerts_active_pl: "alertes actives", no_alerts_site: "Tous les paramètres dans la plage",
    back: "Retour à la vue d'ensemble", target: "Cible",
    ribbon_alert: "demande une intervention", ribbon_watch: "sous surveillance",
    ribbon_fixing: "intervention en cours", acknowledge: "Confirmer",
    acknowledging: "Confirmation…", banner_open: "Ouvrir le site", dismiss: "Fermer",
    alerts_title: "Alertes", alerts_sub: "Alertes actives et passées sur tous les sites",
    active_section: "Actives", history_section: "Historique",
    col_site: "Site", col_param: "Paramètre", col_value: "Valeur", col_state: "État",
    col_when: "Quand", col_action: "Action", close: "Clôturer", none_active: "Aucune alerte active. Tout est dans la plage.",
    ussd_title: "Simulateur USSD", ussd_sub: "L'expérience téléphone simple, sans opérateur télécom",
    ussd_hint_title: "Mode d'emploi",
    ussd_hint: "Choisissez un opérateur ci-dessus, puis composez comme il le ferait sur un téléphone simple. Tout numéro d'opérateur enregistré fonctionne.",
    ussd_hint2: "Menu : 1 relevé du jour · 2 alertes en cours · 3 confirmer (composer, 3, puis le numéro de l'alerte — trois touches) · 4 langue · 0 quitter.",
    dial: "Composer *384#", send: "Envoyer", end_call: "Fin",
    admin_title: "Administration", admin_sub: "Sites, opérateurs, audit et boîte d'envoi",
    register_site: "Enregistrer un site", site_name: "Nom du site", location: "Localité",
    crop: "Culture", connectivity: "Connectivité", create: "Créer le site",
    thresholds: "Seuils du site", save: "Enregistrer", pick_site: "Site",
    th_custom: "Personnalisé pour ce site", th_reset: "Réinitialiser", th_crop_default: "Valeur de la culture",
    nav_analytics: "Analyses", an_title: "Analyse des alertes", an_sub: "30 derniers jours, par site",
    an_site: "Site", an_alerts: "Alertes", an_acked: "Acquittées", an_mtta: "Délai moyen d'acquittement",
    an_mttr: "Délai moyen de résolution", an_none: "Aucune alerte ces 30 derniers jours.", an_min: "min",
    trend_warn: "Sortie de plage dans ~{h} h",
    act_runtime: "{h} h en marche cette semaine",
    sr_title: "Saison par culture", sr_open: "Saison par culture", sr_days: "{n} derniers jours", sr_crop: "Culture", sr_seeds: "Graines", sr_germ: "Levées", sr_plants: "Plantés", sr_alive: "Survie", sr_kg: "Récolté", sr_gpp: "g par plant", sr_sold: "Vendu", sr_rev: "Recettes", sr_price: "FCFA par kg", sr_none: "Rien d'enregistré sur cette période.",
    rp_title: "Rapport mensuel", rp_open: "Rapport mensuel", rp_print: "Imprimer", rp_csv: "Télécharger CSV",
    rp_alerts: "Alertes levées", rp_harvest: "Récolté", rp_readings: "Mesures",
    wx_title: "Météo", wx_heat: "Alerte chaleur {d} : {v} °C — ombrager et surveiller la température de l'eau",
    wx_rain: "Fortes pluies {d} : {v} mm — protéger le matériel extérieur",
    fin_title: "Finances (90 derniers jours)", fin_rev: "Ventes", fin_cost: "Dépenses", fin_profit: "Bénéfice",
    fin_sale: "Enregistrer une vente", fin_spend: "Enregistrer une dépense", fin_amount: "Montant (FCFA)", fin_buyer: "Acheteur",
    fin_cat: { nutrients: "Nutriments", seeds: "Semences", equipment: "Matériel", labour: "Main-d'œuvre", power: "Énergie", other: "Autre" },
    act_title: "Équipements", act_on: "Marche", act_off: "Arrêt", act_pending: "en cours…",
    act_turn_on: "Allumer", act_turn_off: "Éteindre", act_sched: "programmé {a}–{b}",
    act_kind: { pump: "Pompe", valve: "Vanne", light: "Éclairage", fan: "Ventilateur" },
    act_none: "Aucun équipement relié à ce site pour l'instant.",
    log_stock: "Stock", log_item: "Article", log_qty: "Quantité", log_reorder: "Réapprovisionner à",
    log_low: "bas", log_restock: "Réapprovisionner", log_restock_q: "Quelle quantité a été ajoutée ?",
    log_tasks: "Tâches", log_task: "Tâche", log_every: "Répéter tous les (jours)", log_done: "Fait",
    log_overdue: "en retard", log_due_on: "prévu le {d}",
    log_batches: "En culture", log_plants: "Plants", log_days: "Jours avant récolte",
    log_due: "prévu le {d}", log_left: "{n} jours restants", log_mark_done: "Récolté",
    stage: { seedling: "Semis", vegetative: "Croissance", mature: "Maturité", ready: "Prêt à récolter",
             harvested: "Récolté", failed: "Échec" },
    log_water: "Eau", log_litres: "Litres ajoutés", log_lpk: "{v} L par kg récolté (30 jours)",
    log_past: "Lots précédents", log_gpp: "{g} g par plant",
    loss_btn: "Plants perdus", loss_n: "Combien de plants ont été perdus ?", loss_why: "Pourquoi ? (facultatif)", loss_alive: "{p} % en vie",
    upk_title: "Entretien du matériel", upk_name: "Matériel", upk_kind_l: "Type", upk_every: "Entretien tous les (jours)",
    upk_kind: { pump: "Pompe", filter: "Filtre", probe: "Sonde", solar: "Solaire", tank: "Réservoir", tool: "Outil", other: "Autre" },
    upk_due: "Entretien à faire depuis le {d}", upk_next: "prochain entretien le {d}", upk_broken: "En panne : {f}", upk_service: "Entretenu", upk_service_q: "Qu'est-ce qui a été fait ?",
    upk_cost_q: "Combien cela a-t-il coûté en FCFA ? (vide si rien)", upk_break: "En panne", upk_break_q: "Quel est le problème ?", upk_retire: "Retirer", upk_retire_q: "Mettre ce matériel définitivement hors service ?",
    ls_title: "Cours et visites", ls_topic: "Sujet", ls_learners: "Participants", ls_group: "Classe ou groupe", ls_n: "{n} participants", rp_lessons: "Cours donnés", rp_learners: "Participants",
    wrk_title: "Journal de travail", wrk_who: "Qui", wrk_hours: "Heures", wrk_pay: "Payé (FCFA)", wrk_job_l: "Travail", wrk_sum: "{h} heures ces 30 derniers jours", wrk_perkg: "{v} heures par kg récolté",
    wrk_job: { harvest: "Récolte", planting: "Plantation", upkeep: "Entretien", selling: "Vente", other: "Autre" },
    rc_title: "Recettes nutritives", rc_name: "Nom de la recette", rc_items: "Pour 10 L, une par ligne : produit quantité unité", rc_items_ph: "Partie A 20 ml", rc_save: "Enregistrer",
    rc_litres: "Litres à préparer", rc_show: "Calculer", rc_mix: "C'est fait : noter les doses", rc_short: "seulement {n} en stock", rc_bad: "Ligne non comprise : {l}", rc_delete: "Supprimer", rc_delete_q: "Supprimer cette recette ?",
    by_title: "Clients de l'année", by_line: "{n} vente(s) · {kg} kg · {x}", by_last: "dernier achat le {d}", by_open: "{n} commande(s) en cours, {kg} kg",
    ord_title: "Commandes", ord_due: "Pour le", ord_take: "Prendre la commande", ord_by: "pour le {d}", ord_late: "En retard depuis le {d}",
    ord_ok: "les cultures en cours suffisent", ord_short: "il manquera {kg} kg aux cultures en cours", ord_done: "Livrée", ord_done_q: "Marquer comme livrée et enregistrer la vente ?",
    ord_cancel: "Annuler la commande", ord_cancel_q: "Annuler cette commande ?",
    fc_kg: "environ {kg} kg à venir",
    hv_waste: "Dont perte (kg)", hv_wasted: "({kg} kg jetés)", sr_waste: "Pertes",
    hv_batch: "Issu du lot", hv_none: "Aucun lot", hv_opt: "{c}, {n} plants, {d}",
    nur_title: "Pépinière", nur_seeds: "Graines", nur_days: "Jours avant repiquage", nur_n: "{n} graines", nur_up: "{p} % levées", nur_left: "{n} plantules restantes",
    nur_ready: "Prêt à repiquer", nur_due: "À repiquer le {d}", nur_count: "Compter", nur_count_q: "Combien de graines ont levé ?",
    nur_plant: "Repiquer", nur_plant_q: "Combien de plantules repiquez-vous ?", nur_harvest_q: "Jours avant la récolte ?",
    nur_plan: "À semer pour les commandes", nur_sow: "Semer {n} graines avant le {d}", nur_sow_unknown: "Semer avant le {d}", nur_for: "pour {b}", nur_late: "en retard", nur_sow_now: "Semer", nur_rates: "Germination par culture", nur_discard: "Jeter", nur_discard_q: "Jeter ce plateau ?",
    iss_title: "Ravageurs et maladies", iss_name: "Problème", iss_plants: "Plants touchés", iss_n: "{n} plant(s)",
    iss_kind: { pest: "Ravageur", disease: "Maladie", deficiency: "Carence", damage: "Dégât", other: "Autre" },
    iss_kind_l: "Type", iss_sev_l: "Gravité", iss_sev: { 1: "Légère", 2: "Modérée", 3: "Grave" },
    wh_q: "Jours d'attente avant récolte, selon l'étiquette (0 si aucun)", wh_banner: "Traité avec {t} : ne pas récolter avant le {d}", wh_picked: "Récolté avant la fin du délai. Ne pas vendre ni manger avant le {d}.",
    iss_treat: "Traiter", iss_treat_q: "Qu'est-ce qui a été fait ?", iss_treated: "Traité : {t}", iss_resolve: "Résolu",
    log_title: "Journal de la ferme", log_harvests: "Récoltes", log_dosings: "Dosage",
    log_crop: "Culture", log_kg: "kg", log_product: "Produit", log_amount: "Quantité",
    log_add: "Ajouter", log_empty: "Rien d'enregistré pour l'instant.", log_notes: "Notes",
    operators: "Opérateurs", col_user: "Utilisateur", col_role: "Rôle", col_contact: "Contact", col_lang: "Langue", col_site2: "Site",
    locked_until: "Bloqué jusqu'à", unlock: "Débloquer",
    outbox: "Boîte d'envoi", outbox_sub: "Les envois email, SMS et USSD sont simulés — voici ce qui serait parti.",
    col_channel: "Canal", col_recipient: "Destinataire", col_message: "Message", col_status: "Statut",
    audit: "Journal d'audit", audit_sub: "Inaltérable. Chaque lecture, alerte et action.",
    col_battery: "Batterie", col_signal: "Signal", col_fw: "Micrologiciel", issue_key: "Émettre une clé", node_label: "Étiquette", lbl_help: "Ouvrez cette adresse pour voir le site :", lbl_call: "Un problème ? Appelez votre coordinateur.",
    key_confirm: "Émettre une nouvelle clé pour ce nœud ? L'ancienne cesse de fonctionner immédiatement.",
    key_shown: "Clé de l'appareil (affichée une seule fois, copiez-la sur le nœud) :",
    audit_csv: "Télécharger CSV (90 jours)",
    wh_title: "Webhooks", wh_sub: "Les alertes levées sont envoyées en JSON signé à ces URL HTTPS.",
    wh_add: "Ajouter un webhook", wh_shown: "Secret de signature (affiché une seule fois) :", wh_status: "dernier envoi",
    reset_pw: "Réinitialiser le mot de passe", reset_confirm: "Réinitialiser le mot de passe ? L'utilisateur sera déconnecté partout.",
    reset_shown: "Mot de passe temporaire (à transmettre ; à changer ensuite) :",
    crops_manage: "Profils de culture", crop_builtin: "intégré", crop_new: "Nom de la nouvelle culture",
    crop_based_on: "basé sur", crop_delete_confirm: "Supprimer ce profil de culture ?",
    sites_manage: "Sites", deactivate: "Désactiver", reactivate: "Réactiver", inactive: "inactif",
    deactivate_confirm: "Désactiver ce site ? Ses alertes ouvertes seront fermées et il ne recevra plus de mesures.",
    node_health: "État des nœuds", col_node: "Nœud", col_seen: "Vu le", online: "en ligne", offline: "hors ligne",
    all_actions: "Toutes les actions", all_channels: "Tous les canaux",
    param: { ph: "pH", ec: "CE (µS/cm)", water_temp: "Temp. eau (°C)", air_temp: "Temp. air (°C)",
             humidity: "Humidité (%)", water_level: "Niveau d'eau (cm)", light: "Lumière (lux)" },
    state: { watch: "Surveillance", alert_raised: "Alerte levée", notification_sent: "Notification envoyée",
             acknowledged: "Confirmée", resolved: "Résolue", closed: "Clôturée" },
    status: { green: "Sain", amber: "Surveillance", red: "Alerte", offline: "Hors ligne" },
  },
};

let lang = localStorage.getItem("vb_lang") || "en";
const t = (key) => STR[lang][key] ?? key;

/* ---------------- API helper ---------------- */

let token = localStorage.getItem("vb_token") || null;
let me = JSON.parse(localStorage.getItem("vb_me") || "null");

// FastAPI sends `detail` as a string for our own errors but as a list of
// {loc, msg} objects for request validation (422). Turn either into one
// readable line, e.g. "ph_max: Input should be less than or equal to 14".
function errorText(detail) {
  if (!detail) return "";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => {
      const field = (d.loc || []).filter((p) => p !== "body" && p !== "query").join(".");
      return field ? `${field}: ${d.msg}` : d.msg;
    }).join("; ");
  }
  return JSON.stringify(detail);
}

/* ---------------- offline queue ----------------
   Farm-log entries made without signal are kept in localStorage and sent,
   oldest first, when the browser comes back online. Each entry keeps the
   time it was made, so a harvest logged at 7:00 is not dated 16:00. */

const OUTBOX_KEY = "vb_outbox";
const QUEUEABLE = { harvests: "harvested_on", dosings: "dosed_at", water: "topped_on", issues: "found_at", trays: "sown_on", work: "worked_on", notes: null };

/** Today's date where the phone is, as "2026-09-23". */
function localToday() {
  const now = new Date();
  return new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

/** Entries waiting to be sent, oldest first. */
function outbox() { return JSON.parse(localStorage.getItem(OUTBOX_KEY) || "[]"); }

/** The farm-log kind a request belongs to if it may be saved offline (a POST to harvests, dosings, water, issues, trays, work or notes), else null. */
function queueable(path, options) {
  if ((options.method || "GET") !== "POST") return null;
  const m = path.match(/^\/sites\/[^/]+\/(\w+)$/);
  return m && m[1] in QUEUEABLE ? m[1] : null;
}

/** Show a status toast at the bottom of the screen; an empty text hides it. */
function offlineNote(text) {
  let el = document.getElementById("offline-note");
  if (!el) {
    el = Object.assign(document.createElement("div"), { id: "offline-note", className: "offline-note" });
    el.setAttribute("role", "status");
    document.body.appendChild(el);
  }
  el.textContent = text;
  el.hidden = !text;
}

/** Send the signed-in person's saved entries, oldest first. Stops at the first network failure and drops entries the server refuses. */
async function flushOutbox() {
  // Only send what the signed-in person logged: a shared phone must not
  // post one operator's entries under another's name.
  const all = outbox();
  const items = all.filter((i) => !i.user || (me && i.user === me.username));
  const others = all.filter((i) => !items.includes(i));
  if (!items.length || !token) return;
  let sent = 0;
  for (const item of items) {
    try {
      await api(item.path, { method: "POST", body: item.body, noQueue: true });
      sent++;
    } catch (err) {
      if (err.offline) break;  // still no signal: keep the rest
      sent++;  // the server refused it (e.g. a deleted batch): drop it
    }
  }
  localStorage.setItem(OUTBOX_KEY, JSON.stringify([...others, ...items.slice(sent)]));
  offlineNote(items.length > sent ? t("off_saved").replace("{n}", items.length - sent)
    : t("off_sent").replace("{n}", sent));
  if (items.length === sent) setTimeout(() => offlineNote(""), 5000);
}
window.addEventListener("online", flushOutbox);

/** Call the API with the bearer token and return the parsed JSON. Farm-log POSTs made offline are queued and return the body with queued: true. */
async function api(path, options = {}) {
  let res;
  try {
    res = await fetchApi(path, options);
  } catch (err) {
    const kind = !options.noQueue && queueable(path, options);
    if (!kind) { err.offline = true; throw err; }
    const body = JSON.parse(options.body || "{}");
    if (QUEUEABLE[kind] && !body[QUEUEABLE[kind]]) body[QUEUEABLE[kind]] = kind === "work" ? localToday() : new Date().toISOString();
    const items = [...outbox(), { path, body: JSON.stringify(body), user: me && me.username }];
    localStorage.setItem(OUTBOX_KEY, JSON.stringify(items));
    offlineNote(t("off_saved").replace("{n}", items.length));
    return { ...body, queued: true };
  }
  return handleResponse(path, res);
}

/** The raw fetch, with JSON and auth headers added. */
function fetchApi(path, options) {
  return fetch(API + path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    },
  });
}

/** Turn a response into JSON or a readable error; a 401 outside sign-in logs the user out. */
async function handleResponse(path, res) {
  // A 401 on login is a wrong password, not an expired session.
  if (res.status === 401 && path !== "/auth/login") { logout(); throw new Error("unauthorized"); }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(errorText(body.detail) || res.statusText);
  }
  return res.status === 204 ? null : res.json();
}

/* ---------------- auth ---------------- */

/** Show the sign-in screen and hide the app. */
function showLogin() {
  document.getElementById("login-screen").classList.remove("hidden");
  document.getElementById("app").classList.add("hidden");
  applyI18n();
}

/** Show the app for the signed-in user, with the admin tab only for admins. */
function showApp() {
  document.getElementById("login-screen").classList.add("hidden");
  document.getElementById("app").classList.remove("hidden");
  document.getElementById("whoami").textContent = `${me.name}`;
  document.getElementById("nav-admin").style.display = me.role === "admin" ? "" : "none";
  applyI18n();
  route();
}

/** Forget the session and any offline API copies, then show the sign-in screen. */
function logout() {
  token = null; me = null;
  localStorage.removeItem("vb_token");
  localStorage.removeItem("vb_me");
  // Offline copies of API answers belong to the signed-in user.
  if (window.caches) caches.delete("vb-api-v1");
  showLogin();
}

// The Log out button also revokes the token server-side, so a copied token
// (or a shared tablet's storage) stops working. Best effort: if the network
// is down the local session is still cleared.
async function logoutEverywhere() {
  if (token) {
    try { await api("/auth/logout", { method: "POST" }); } catch (_) { /* offline */ }
  }
  logout();
}

// v1 has no real login yet — the five roles are demo accounts you pick to
// explore the system as that user. Each chip signs in with the shared demo
// password behind the scenes.
async function signInAs(username, password = "demo1234") {
  const data = await api("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  token = data.token; me = data.user;
  localStorage.setItem("vb_token", token);
  localStorage.setItem("vb_me", JSON.stringify(me));
  // Default to the account's profile language, but never override a language
  // the user picked with the toggle themselves.
  if (me.language && !localStorage.getItem("vb_lang_manual")) {
    lang = me.language;
    localStorage.setItem("vb_lang", lang);
  }
  location.hash = "#/overview";
  showApp();
}

document.querySelectorAll(".role-chips .chip").forEach((chip) => {
  chip.addEventListener("click", async () => {
    const errEl = document.getElementById("login-error");
    errEl.classList.add("hidden");
    chip.classList.add("chip-loading");
    try {
      await signInAs(chip.dataset.user);
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
      chip.classList.remove("chip-loading");
    }
  });
});

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  const errEl = document.getElementById("login-error");
  errEl.classList.add("hidden");
  try {
    await signInAs(f.get("username").trim(), f.get("password"));
    e.target.reset();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  }
});

document.getElementById("logout").addEventListener("click", logoutEverywhere);

/* ---------------- i18n wiring ---------------- */

/** Re-translate every element marked with data-i18n and set the page language. */
function applyI18n() {
  // Screen readers pick their voice from <html lang>.
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    el.placeholder = t(el.dataset.i18nPlaceholder);
  });
  document.getElementById("lang-toggle").textContent = lang === "en" ? "FR" : "EN";
}

document.getElementById("lang-toggle").addEventListener("click", () => {
  lang = lang === "en" ? "fr" : "en";
  localStorage.setItem("vb_lang", lang);
  // A manual toggle is an explicit choice: stop login from resetting the
  // language to the account's profile language after this.
  localStorage.setItem("vb_lang_manual", "1");
  applyI18n();
  route();
});

/* ---------------- banner (real dashboard notification channel) ---------------- */

// Banners are rendered in the *viewer's* current UI language from the
// notification's structured fields. The stored `message` (fixed in the
// recipient's language at send time) is only a fallback — and remains the
// canonical record shown in the admin outbox.
function bannerText(n) {
  if (!n.parameter) return n.message;
  return t("banner_alert")
    .replace("{site}", n.site_name || "")
    .replace("{param}", t("param")[n.parameter])
    .replace("{val}", n.trigger_value)
    .replace("{band}", `${n.band_min}–${n.band_max}`);
}

/** Refresh the alert banners from the unread notification feed. */
async function pollBanners() {
  if (!token) return;
  try {
    const notes = await api("/notifications?unread_only=true&limit=3");
    const area = document.getElementById("banner-area");
    area.innerHTML = "";
    notes.forEach((n) => {
      const div = document.createElement("div");
      div.className = "banner" + (n.site_id ? " clickable" : "");
      div.innerHTML = `<span>⚠</span><span class="banner-msg">${escapeHtml(bannerText(n))}</span>
        <span class="banner-go">${t("banner_open")} →</span>
        <button class="banner-dismiss" title="${t("dismiss")}">✕</button>`;
      // Clicking the banner (anywhere but the ✕) opens the affected site so
      // the operator can acknowledge and resolve the issue there.
      div.addEventListener("click", (e) => {
        if (e.target.closest(".banner-dismiss")) return;
        if (n.site_id) location.hash = `#/site/${n.site_id}`;
      });
      div.querySelector(".banner-dismiss").addEventListener("click", async (e) => {
        e.stopPropagation();
        div.remove();
        try { await api(`/notifications/${n.id}/read`, { method: "POST" }); } catch (_) {}
      });
      area.appendChild(div);
    });
  } catch (e) { /* polling failure is non-fatal */ }
}

/* ---------------- router ---------------- */

let pollTimer = null;
let charts = [];

/** Free the current page's charts before rendering another. */
function destroyCharts() { charts.forEach((c) => c.destroy()); charts = []; }

/* Inputs that only carry a placeholder have no accessible name once the
   user starts typing; give each one an aria-label from its placeholder. */
function labelFields(root) {
  root.querySelectorAll("input[placeholder]:not([aria-label]), select:not([aria-label])").forEach((el) => {
    if (el.closest("label") || (el.id && root.querySelector(`label[for="${el.id}"]`))) return;
    const name = el.placeholder || el.name;
    if (name) el.setAttribute("aria-label", name);
  });
}

/** Render the page for the current URL hash and set up its polling. */
function route() {
  if (!token) return;
  destroyCharts();
  if (window.Farm) Farm.unmount();
  if (pollTimer) clearInterval(pollTimer);

  const hash = location.hash || "#/overview";
  document.querySelectorAll(".topnav a").forEach((a) => {
    a.classList.toggle("active", hash.startsWith(a.getAttribute("href")) ||
      (a.getAttribute("href") === "#/overview" && hash.startsWith("#/site/")));
  });

  const view = document.getElementById("view");
  let render;
  if (hash.startsWith("#/label/")) render = () => renderNodeLabel(view, hash.split("/")[2], hash.split("/")[3]);
  else if (hash.startsWith("#/compare/")) render = () => renderCompare(view, hash.split("/")[2], hash.split("/")[3]);
  else if (hash.startsWith("#/season/")) render = () => renderSeason(view, hash.split("/")[2], Number(hash.split("/")[3]) || 180);
  else if (hash.startsWith("#/report/all/")) render = () => renderOrgReport(view, hash.split("/")[3]);
  else if (hash.startsWith("#/report/")) render = () => renderReport(view, hash.split("/")[2], hash.split("/")[3]);
  else if (hash.startsWith("#/site/")) render = () => renderSite(view, hash.split("/")[2]);
  else if (hash.startsWith("#/alerts")) render = () => renderAlerts(view);
  else if (hash.startsWith("#/analytics")) render = () => renderAnalytics(view);
  else if (hash.startsWith("#/profile")) render = () => renderProfile(view);
  else if (hash.startsWith("#/ussd")) render = () => renderUssd(view);
  else if (hash.startsWith("#/admin")) render = () => renderAdmin(view);
  else render = () => renderOverview(view);

  Promise.resolve(render()).then(() => labelFields(view)).catch(() => {});
  pollBanners();
  if (navigator.onLine) flushOutbox();
  // USSD and admin pages don't need chart re-renders every 30 s.
  if (!["#/ussd", "#/admin", "#/profile", "#/report", "#/season", "#/compare", "#/label"].some((p) => hash.startsWith(p))) {
    pollTimer = setInterval(() => { render(); pollBanners(); }, POLL_MS);
  } else {
    pollTimer = setInterval(pollBanners, POLL_MS);
  }
}

window.addEventListener("hashchange", route);

/* ---------------- helpers ---------------- */

/** Escape text for safe use inside HTML. */
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/** A time of day in the user's language, or a dash when missing. */
function fmtTime(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString(lang === "fr" ? "fr-FR" : "en-GB",
    { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

/** A calendar day ("2026-09-21") in the user's language, without shifting it to another time zone. */
function fmtDay(day) {
  return new Date(`${day}T00:00:00`).toLocaleDateString(lang === "fr" ? "fr-FR" : "en-GB",
    { day: "2-digit", month: "short" });
}

/** A short date and time in the user's language, or a dash when missing. */
function fmtDateTime(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(lang === "fr" ? "fr-FR" : "en-GB",
    { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

/* ---------------- overview ---------------- */

// A plain SVG plot of site coordinates, coloured by status. No map tiles:
// it has to work offline and on 2G.
function renderSiteMap(el, sites) {
  const placed = sites.filter((s) => s.latitude != null && s.longitude != null);
  const missing = sites.length - placed.length;
  if (!placed.length) { el.remove(); return; }
  const W = 600, H = 360, pad = 50;
  const lats = placed.map((s) => s.latitude), lons = placed.map((s) => s.longitude);
  const [minLat, maxLat, minLon, maxLon] = [Math.min(...lats), Math.max(...lats), Math.min(...lons), Math.max(...lons)];
  const span = Math.max(maxLat - minLat, maxLon - minLon, 0.05);
  const scale = Math.min(W - 2 * pad, H - 2 * pad) / span;
  // Centre the plot, then fan out sites that share coordinates (same town).
  const cx = W / 2 - ((minLon + maxLon) / 2 - minLon) * scale, cy = H / 2 + ((minLat + maxLat) / 2 - minLat) * scale;
  const seen = {};
  const pins = placed.map((s) => {
    const key = `${s.latitude},${s.longitude}`;
    const n = (seen[key] = (seen[key] ?? -1) + 1);
    return { s, x: cx + (s.longitude - minLon) * scale, y: cy - (s.latitude - minLat) * scale + n * 22 };
  });
  el.innerHTML = `<h2>${t("map_title")}</h2>
    <svg class="site-map" viewBox="0 0 ${W} ${H}" role="img" aria-label="${t("map_title")}">
      ${pins.map(({ s, x, y }) => {
        const right = x > W / 2;
        return `<a href="#/site/${s.id}"><g class="map-pin ${s.status}">
        <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="9"><title>${escapeHtml(s.name)}: ${t("status")[s.status]}</title></circle>
        <text x="${(right ? x - 14 : x + 14).toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="${right ? "end" : "start"}">${escapeHtml(s.name)}</text>
      </g></a>`;
      }).join("")}
    </svg>
    ${missing ? `<p class="muted">${t("map_none").replace("{n}", missing)}</p>` : ""}`;
}

/** The overview: a card per site, the user's own site first, and the site map. */
async function renderOverview(view) {
  const sites = await api("/sites");
  const mySite = me.site_id;
  view.innerHTML = `
    <h1 class="page-title">${t("overview_title")}</h1>
    <p class="page-sub">${t("overview_sub")}
      · <a href="#/report/all/${new Date().toISOString().slice(0, 7)}">${t("rp_org")}</a></p>
    <div class="site-grid"></div>
    <div class="section" id="site-map"></div>`;
  renderSiteMap(view.querySelector("#site-map"), sites);
  const grid = view.querySelector(".site-grid");
  sites
    .sort((a, b) => (a.id === mySite ? -1 : b.id === mySite ? 1 : 0))
    .forEach((s) => {
      const a = document.createElement("a");
      a.className = "site-card";
      a.href = `#/site/${s.id}`;
      const typeLabel = s.site_type === "school" ? t("school") : t("community");
      const alertsLine = s.active_alerts > 0
        ? `${s.active_alerts} ${s.active_alerts > 1 ? t("alerts_active_pl") : t("alerts_active")}`
        : t("no_alerts_site");
      a.innerHTML = `
        <div class="status-row">
          <span class="traffic ${s.status}"></span>
          <span class="status-label ${s.status}">${t("status")[s.status]}</span>
        </div>
        <h3>${escapeHtml(s.name)}</h3>
        <p class="meta">${typeLabel} · ${escapeHtml(s.location)} · ${escapeHtml(s.crop_name)}<br>
          ${alertsLine}<br>
          <span class="muted">${t("last_update")} ${fmtTime(s.last_updated)}</span></p>`;
      grid.appendChild(a);
    });
}

/* ---------------- per-site dashboard ---------------- */

// Chart.js plugin: shade the crop's target band in light green across the
// plot area, so "healthy" is visible at a glance.
const bandPlugin = {
  id: "band",
  beforeDatasetsDraw(chart, args, opts) {
    if (opts.min == null) return;
    const { ctx, chartArea, scales } = chart;
    const y1 = scales.y.getPixelForValue(opts.max);
    const y2 = scales.y.getPixelForValue(opts.min);
    ctx.save();
    ctx.fillStyle = "rgba(47, 158, 95, 0.10)";
    ctx.fillRect(chartArea.left, y1, chartArea.right - chartArea.left, y2 - y1);
    ctx.restore();
  },
};

/** One site: live farm view, readings, charts, equipment, weather, notes and the farm log. */
async function renderSite(view, siteId) {
  const [site, series, alerts, trends] = await Promise.all([
    api(`/sites/${siteId}`),
    api(`/readings?site_id=${siteId}&hours=24`),
    api(`/alerts?site_id=${siteId}&active=true`),
    api(`/analytics/trends?site_id=${siteId}`).catch(() => []),
  ]);

  // Build the skeleton (and the animated farm scene) only when arriving at
  // this site; poll ticks update in place so CSS animations never reset.
  const rebuild = charts.length === 0 || view.dataset.siteId !== siteId;
  if (rebuild) {
    destroyCharts();
    if (window.Farm) Farm.unmount();
    view.dataset.siteId = siteId;
    view.innerHTML = `
      <a class="back-link" href="#/overview">← ${t("back")}</a>
      <div class="site-header">
        <h1 class="page-title">${escapeHtml(site.name)}</h1>
        <span class="muted">${escapeHtml(site.location)} · ${escapeHtml(site.crop_name)}</span>
      </div>
      <p class="page-sub">${site.site_type === "school" ? t("school") : t("community")}
        · <span id="site-updated"></span>
        · <a href="#/report/${siteId}/${new Date().toISOString().slice(0, 7)}">${t("rp_open")}</a>
        · <a href="#/season/${siteId}/180">${t("sr_open")}</a>
        · <a href="#/compare/${siteId}/">${t("cmp_title")}</a></p>
      <div id="site-ribbon"></div>
      <div id="farm-panel" class="farm-panel"></div>
      <section class="section notes" id="notes"></section>
      <section class="weather" id="weather"></section>
      <section class="farm-log" id="equipment"></section>
      <div class="chart-grid"></div>
      <section class="farm-log" id="farm-log"></section>`;
    renderFarmLog(document.getElementById("farm-log"), siteId, site.crop_name);
    renderEquipment(document.getElementById("equipment"), siteId);
    renderWeather(document.getElementById("weather"), siteId);
    renderNotes(document.getElementById("notes"), siteId);

    const grid = view.querySelector(".chart-grid");
    series.forEach((s) => {
      const card = document.createElement("div");
      card.className = "chart-card";
      card.innerHTML = `
        <div class="chart-head">
          <h3>${t("param")[s.parameter]}</h3>
          <span class="value-badge" id="badge-${s.parameter}">—</span>
        </div>
        <p class="band-note">${t("target")}: ${s.band_min} – ${s.band_max}
          <span class="trend-note" id="trend-${s.parameter}"></span></p>
        <div class="chart-wrap"><canvas></canvas></div>`;
      grid.appendChild(card);

      const chart = new Chart(card.querySelector("canvas"), {
        type: "line",
        data: {
          datasets: [{
            data: [],
            borderColor: "#2f6fa8",
            borderWidth: 1.6,
            pointRadius: 0,
            tension: 0.3,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: false,
          plugins: {
            legend: { display: false },
            band: { min: s.band_min, max: s.band_max },
            tooltip: { intersect: false, mode: "index" },
          },
          scales: {
            x: {
              type: "linear",
              ticks: {
                maxTicksLimit: 6,
                callback: (v) => new Date(v).toLocaleTimeString(lang === "fr" ? "fr-FR" : "en-GB",
                  { hour: "2-digit", minute: "2-digit" }),
              },
              grid: { display: false },
            },
            y: { grid: { color: "#f0f0f2" } },
          },
        },
        plugins: [bandPlugin],
      });
      chart._param = s.parameter;
      charts.push(chart);
    });
    if (window.Farm) Farm.mount(document.getElementById("farm-panel"), site);
  }

  // Update pass (runs on first render and every poll).
  document.getElementById("site-updated").textContent =
    `${t("last_update")} ${fmtTime(site.last_updated)}`;
  document.getElementById("site-ribbon").innerHTML = buildRibbon(alerts);
  wireRibbon(view, () => renderSite(view, siteId));

  series.forEach((s) => {
    const chart = charts.find((c) => c._param === s.parameter);
    if (chart) {
      chart.data.datasets[0].data =
        s.points.map((p) => ({ x: new Date(p.ts).getTime(), y: p.value }));
      chart.update("none");
    }
    const badge = document.getElementById(`badge-${s.parameter}`);
    if (badge) {
      badge.textContent = s.latest ?? "—";
      badge.className = "value-badge " + (s.in_band === null ? "" : s.in_band ? "in" : "out");
    }
  });
  trends.forEach((tr) => {
    const el = document.getElementById(`trend-${tr.parameter}`);
    if (el) el.textContent = tr.warning ? t("trend_warn").replace("{h}", tr.hours_to_edge) : "";
  });
  if (window.Farm) Farm.push(series, alerts);
}

// A sticker for the enclosure: which site and node this is, and the
// address that opens the site page on a phone.
async function renderNodeLabel(view, siteId, nodeId) {
  const site = await api(`/sites/${siteId}`);
  const node = site.nodes.find((n) => n.id === nodeId) || {};
  const url = `${location.origin}${location.pathname}#/site/${siteId}`;
  view.innerHTML = `
    <div class="no-print"><a class="back-link" href="#/admin">← ${t("back")}</a>
      · <button class="btn-secondary" onclick="window.print()">${t("rp_print")}</button></div>
    <div class="node-label">
      <div class="nl-brand">VertiBottle</div>
      <div class="nl-site">${escapeHtml(site.name)}</div>
      <div>${escapeHtml(node.label || "")} · <span class="mono">${nodeId.slice(0, 8)}</span></div>
      <div class="muted">${t("lbl_help")}</div>
      <div class="mono nl-url">${escapeHtml(url)}</div>
      <div class="muted">${t("lbl_call")}</div>
    </div>`;
}

/** Two sites' month side by side. */
async function renderCompare(view, a, b) {
  const month = new Date().toISOString().slice(0, 7);
  const [sites, ra, rb] = await Promise.all([api("/sites"),
    api(`/sites/${a}/report?month=${month}`), b ? api(`/sites/${b}/report?month=${month}`) : null]);
  const cell = (c) => c && c.mean != null ? `${c.mean} <span class="muted">(${c.min}–${c.max})</span>` : "—";
  const pick = `<select id="cmp-b" aria-label="${t("cmp_pick")}"><option value="">${t("cmp_pick")}</option>
    ${sites.filter((s) => s.id !== a).map((s) => `<option value="${s.id}" ${s.id === b ? "selected" : ""}>${escapeHtml(s.name)}</option>`).join("")}</select>`;
  view.innerHTML = `
    <a class="back-link" href="#/site/${a}">← ${t("back")}</a>
    <h1 class="page-title">${t("cmp_title")}</h1>
    <p class="page-sub">${month} · ${pick}</p>
    <table class="data-table"><thead><tr><th></th><th>${escapeHtml(ra.site)}</th><th>${rb ? escapeHtml(rb.site) : ""}</th></tr></thead>
      <tbody>${ra.conditions.map((c, i) => `<tr><td>${t("param")[c.parameter]}</td><td>${cell(c)}</td><td>${rb ? cell(rb.conditions[i]) : ""}</td></tr>`).join("")}
      <tr><th>${t("rp_alerts")}</th><td>${ra.alerts}</td><td>${rb ? rb.alerts : ""}</td></tr>
      <tr><th>${t("rp_harvest")}</th><td>${ra.harvested_kg} kg</td><td>${rb ? `${rb.harvested_kg} kg` : ""}</td></tr>
      </tbody></table>`;
  document.getElementById("cmp-b").addEventListener("change", (e) => { location.hash = `#/compare/${a}/${e.target.value}`; });
}

// Files behind the API need the bearer token, so fetch them as a blob
// rather than following a plain link.
async function download(url, filename) {
  const res = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
  if (!res.ok) { alert(res.statusText); return; }
  const href = URL.createObjectURL(await res.blob());
  Object.assign(document.createElement("a"), { href, download: filename }).click();
  URL.revokeObjectURL(href);
}

/** The network report: every site's month and the totals. */
async function renderOrgReport(view, month) {
  const r = await api(`/report?month=${month}`);
  const xaf = (n) => `${Number(n).toLocaleString(lang === "fr" ? "fr-FR" : "en-GB")} XAF`;
  const [y, m] = month.split("-").map(Number);
  const shift = (d) => new Date(Date.UTC(y, m - 1 + d, 1)).toISOString().slice(0, 7);
  const row = (x, label) => `<tr><td>${label}</td><td>${x.alerts}</td><td>${x.harvested_kg} kg</td>
    <td>${xaf(x.revenue)}</td><td>${xaf(x.costs)}</td><td><b>${xaf(x.profit)}</b></td><td>${x.learners}</td></tr>`;
  view.innerHTML = `
    <div class="no-print"><a class="back-link" href="#/overview">← ${t("back")}</a>
      <a href="#/report/all/${shift(-1)}">‹</a> <b>${month}</b> <a href="#/report/all/${shift(1)}">›</a>
      · <button class="btn-secondary" onclick="window.print()">${t("rp_print")}</button></div>
    <h1 class="page-title">${t("rp_org")}</h1>
    <p class="page-sub">${month}</p>
    <table class="data-table"><thead><tr><th>${t("rp_site")}</th><th>${t("rp_alerts")}</th><th>${t("rp_harvest")}</th>
      <th>${t("fin_rev")}</th><th>${t("fin_cost")}</th><th>${t("fin_profit")}</th><th>${t("rp_learners")}</th></tr></thead>
      <tbody>${r.sites.map((x) => row(x, escapeHtml(x.site))).join("")}</tbody>
      <tfoot>${row(r.totals, `<b>${t("rp_total")}</b>`)}</tfoot></table>`;
}

/** How each crop did at a site over the last days: seed to sale, one row per crop. */
async function renderSeason(view, siteId, days) {
  const rows = await api(`/sites/${siteId}/report/crops?days=${days}`);
  const n = (v, unit = "") => (v == null ? "—" : `${Number(v).toLocaleString(lang === "fr" ? "fr-FR" : "en-GB")}${unit}`);
  const head = ["sr_crop", "sr_seeds", "sr_germ", "sr_plants", "sr_alive", "sr_kg", "sr_waste", "sr_gpp", "sr_sold", "sr_rev", "sr_price"];
  view.innerHTML = `
    <div class="no-print"><a class="back-link" href="#/site/${siteId}">← ${t("back")}</a>
      ${[90, 180, 365].map((d) => d === days ? `<b>${t("sr_days").replace("{n}", d)}</b>` : `<a href="#/season/${siteId}/${d}">${t("sr_days").replace("{n}", d)}</a>`).join(" · ")}
      · <button class="btn-secondary" onclick="window.print()">${t("rp_print")}</button></div>
    <h1 class="page-title">${t("sr_title")}</h1>
    ${rows.length ? `<div class="table-scroll"><table class="data-table"><thead><tr>${head.map((h) => `<th>${t(h)}</th>`).join("")}</tr></thead>
      <tbody>${rows.map((r) => `<tr><td><b>${escapeHtml(r.crop_name)}</b></td><td>${n(r.seeds)}</td><td>${n(r.germination_percent, "%")}</td>
        <td>${n(r.plants)}</td><td>${n(r.survival_percent, "%")}</td><td>${n(r.harvested_kg, " kg")}</td><td>${n(r.waste_percent, "%")}</td><td>${n(r.grams_per_plant)}</td>
        <td>${n(r.sold_kg, " kg")}</td><td>${n(r.revenue)}</td><td>${n(r.price_per_kg)}</td></tr>`).join("")}</tbody></table></div>`
      : `<p class="muted">${t("sr_none")}</p>`}`;
}

/** One site's printable monthly report. */
async function renderReport(view, siteId, month) {
  const r = await api(`/sites/${siteId}/report?month=${month}`);
  const xaf = (n) => `${Number(n).toLocaleString(lang === "fr" ? "fr-FR" : "en-GB")} XAF`;
  const [y, m] = month.split("-").map(Number);
  const shift = (d) => { const dt = new Date(Date.UTC(y, m - 1 + d, 1)); return dt.toISOString().slice(0, 7); };
  view.innerHTML = `
    <div class="no-print"><a class="back-link" href="#/site/${siteId}">← ${t("back")}</a>
      <a href="#/report/${siteId}/${shift(-1)}">‹</a> <b>${month}</b> <a href="#/report/${siteId}/${shift(1)}">›</a>
      · <button class="btn-secondary" onclick="window.print()">${t("rp_print")}</button>
      · <a href="${API}/sites/${siteId}/report.csv?month=${month}" id="rp-csv">${t("rp_csv")}</a></div>
    <h1 class="page-title">${t("rp_title")}: ${escapeHtml(r.site)}</h1>
    <p class="page-sub">${month}</p>
    <table class="data-table"><tbody>
      <tr><th>${t("rp_alerts")}</th><td>${r.alerts}</td></tr>
      <tr><th>${t("rp_harvest")}</th><td>${r.harvested_kg} kg</td></tr>
      <tr><th>${t("fin_rev")}</th><td>${xaf(r.revenue)}</td></tr>
      <tr><th>${t("fin_cost")}</th><td>${xaf(r.costs)}</td></tr>
      <tr><th>${t("fin_profit")}</th><td><b>${xaf(r.profit)}</b></td></tr>
      <tr><th>${t("rp_lessons")}</th><td>${r.lessons}</td></tr>
      <tr><th>${t("rp_learners")}</th><td>${r.learners}</td></tr>
    </tbody></table>
    <h2>${t("rp_readings")}</h2>
    <table class="data-table"><thead><tr><th></th><th>min</th><th>max</th><th>avg</th><th>${t("target")}</th></tr></thead>
      <tbody>${r.conditions.map((c) => `<tr><td>${t("param")[c.parameter]}</td><td>${c.min ?? "—"}</td>
        <td>${c.max ?? "—"}</td><td>${c.mean ?? "—"}</td><td>${c.band_min} – ${c.band_max}</td></tr>`).join("")}</tbody></table>`;
  document.getElementById("rp-csv").addEventListener("click", (e) => {
    e.preventDefault();
    download(e.target.href, `${r.site}_${month}.csv`);
  });
}

// Phone photos are several MB; scale to 800 px and JPEG-compress so a note
// stays under the server's 300 kB cap and uploads on 2G.
async function shrinkPhoto(file, max = 800) {
  const img = await createImageBitmap(file);
  const k = Math.min(1, max / Math.max(img.width, img.height));
  const canvas = Object.assign(document.createElement("canvas"), { width: Math.round(img.width * k), height: Math.round(img.height * k) });
  canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
  for (const q of [0.7, 0.5, 0.35]) {
    const url = canvas.toDataURL("image/jpeg", q);
    if (url.length < 290000) return url;
  }
  return null;
}

/** The site's latest handover notes and the form to post one. */
async function renderNotes(el, siteId) {
  const notes = await api(`/sites/${siteId}/notes?limit=5`);
  el.innerHTML = `<h2>${t("nt_title")}</h2>
    <ul class="log-list">${notes.map((n) => `<li class="${n.pinned ? "pinned" : ""}">
      ${n.pinned ? "📌 " : ""}${escapeHtml(n.body)}
      ${n.photo && n.photo.startsWith("data:image/") ? `<br><img class="note-photo" src="${n.photo}" alt="">` : ""}
      <span class="muted">— ${escapeHtml(n.author || "")}, ${fmtDateTime(n.created_at)}</span>
      <button class="btn-secondary note-del" data-id="${n.id}" aria-label="delete">✕</button></li>`).join("")}</ul>
    <form id="note-form" class="filter-row">
      <input name="body" required maxlength="2000" placeholder="${t("nt_ph")}" aria-label="${t("nt_title")}">
      <label><input type="checkbox" name="pinned"> ${t("nt_pin")}</label>
      <label>${t("nt_photo")} <input type="file" name="photo" accept="image/*" capture="environment"></label>
      <button class="btn-secondary">${t("nt_add")}</button>
    </form>`;
  el.querySelector("#note-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const file = f.get("photo");
    const photo = file && file.size ? await shrinkPhoto(file) : null;
    await api(`/sites/${siteId}/notes`, { method: "POST", body: JSON.stringify({ body: f.get("body"), pinned: f.get("pinned") === "on", photo }) });
    renderNotes(el, siteId);
  });
  el.querySelectorAll(".note-del").forEach((b) => b.addEventListener("click", async () => {
    try { await api(`/sites/${siteId}/notes/${b.dataset.id}`, { method: "DELETE" }); } catch (err) { alert(err.message); }
    renderNotes(el, siteId);
  }));
}

/** The five-day forecast with any heat or rain warnings. */
async function renderWeather(el, siteId) {
  const wx = await api(`/sites/${siteId}/weather`).catch(() => null);
  if (!wx || !wx.available) { el.innerHTML = ""; return; }
  const day = (iso) => new Date(iso).toLocaleDateString(lang === "fr" ? "fr-FR" : "en-GB", { weekday: "short", day: "numeric" });
  const warn = wx.warnings.map((w) => {
    const [kind, d, v] = w.split(":");
    return `<p class="wx-warn">⚠ ${t(kind === "heat" ? "wx_heat" : "wx_rain").replace("{d}", day(d)).replace("{v}", v)}</p>`;
  }).join("");
  el.innerHTML = `<h2>${t("wx_title")}</h2>${warn}<div class="wx-row">${wx.days.map((d) => `
    <div class="wx-day"><div class="muted">${day(d.date)}</div>
      <div><b>${Math.round(d.temp_max)}°</b> / ${Math.round(d.temp_min)}°</div>
      <div class="muted">${d.rain_mm ? `${d.rain_mm} mm` : "—"}</div></div>`).join("")}</div>`;
}

/** Minutes after midnight as HH:MM. */
function hhmm(minutes) {
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

/** Equipment cards with state, weekly on-time, schedule and a switch button. */
async function renderEquipment(el, siteId) {
  const [items, runtime] = await Promise.all([api(`/sites/${siteId}/actuators`),
    api(`/sites/${siteId}/actuators/runtime?days=7`)]);
  const hours = Object.fromEntries(runtime.map((r) => [r.id, r.hours]));
  el.innerHTML = `<h2>${t("act_title")}</h2>` + (items.length ? `<div class="act-grid">${items.map((a) => `
    <div class="act-card ${a.state ? "on" : ""}">
      <div><b>${escapeHtml(a.label)}</b> <span class="muted">${t("act_kind")[a.kind] || a.kind}</span></div>
      <div class="act-state">${a.pending ? t("act_pending") : a.state ? t("act_on") : t("act_off")}</div>
      <div class="muted">${t("act_runtime").replace("{h}", hours[a.id] ?? 0)}</div>
      ${a.schedule_on != null ? `<div class="muted">${t("act_sched").replace("{a}", hhmm(a.schedule_on)).replace("{b}", hhmm(a.schedule_off))}</div>` : ""}
      <button class="btn-secondary act-switch" data-id="${a.id}" data-on="${!a.state}">
        ${a.state ? t("act_turn_off") : t("act_turn_on")}</button>
    </div>`).join("")}</div>` : `<p class="muted">${t("act_none")}</p>`);
  el.querySelectorAll(".act-switch").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    await api(`/sites/${siteId}/actuators/${b.dataset.id}/switch`,
      { method: "POST", body: JSON.stringify({ on: b.dataset.on === "true" }) });
    renderEquipment(el, siteId);
  }));
}

/** The farm log: tasks, batches, money, stock, harvests, dosing and water. */
async function renderFarmLog(el, siteId, cropName) {
  const [harvests, dosings, batches, tasks, stock, money, water, waterSum, issues, trays, forecast, orders, shortfall, germination, kit, work, workSum, plan, buyers, recipes, withholding, lessons] = await Promise.all([
    api(`/sites/${siteId}/harvests`),
    api(`/sites/${siteId}/dosings`),
    api(`/sites/${siteId}/batches`),
    api(`/sites/${siteId}/tasks`),
    api(`/sites/${siteId}/stock`),
    api(`/sites/${siteId}/profit?days=90`),
    api(`/sites/${siteId}/water`),
    api(`/sites/${siteId}/water/summary?days=30`),
    api(`/sites/${siteId}/issues?active=true`),
    api(`/sites/${siteId}/trays?active=true`),
    api(`/sites/${siteId}/batches/forecast`),
    api(`/sites/${siteId}/orders?active=true`),
    api(`/sites/${siteId}/orders/shortfall`),
    api(`/sites/${siteId}/trays/germination`),
    api(`/sites/${siteId}/equipment`),
    api(`/sites/${siteId}/work`),
    api(`/sites/${siteId}/work/summary?days=30`),
    api(`/sites/${siteId}/trays/plan`),
    api(`/sites/${siteId}/buyers?days=365`),
    api(`/sites/${siteId}/recipes`),
    api(`/sites/${siteId}/issues/withholding`),
    api(`/sites/${siteId}/lessons?limit=10`),
  ]);
  const xaf = (n) => `${Number(n).toLocaleString(lang === "fr" ? "fr-FR" : "en-GB")} XAF`;
  const growing = batches.filter((b) => b.status === "growing");
  const expectedKg = Object.fromEntries(forecast.map((f) => [f.batch_id, f.expected_kg]));
  const shortKg = Object.fromEntries(shortfall.map((s) => [s.order_id, s.short_kg]));
  const done = batches.filter((b) => b.status === "harvested").slice(0, 5);
  const list = (rows, fmt) => rows.length
    ? `<ul class="log-list">${rows.slice(0, 10).map(fmt).join("")}</ul>`
    : `<p class="muted">${t("log_empty")}</p>`;
  el.innerHTML = `
    <h2>${t("log_title")}</h2>
    <div class="log-grid">
      <div class="log-card">
        <h3>${t("log_tasks")}</h3>
        <form id="task-form" class="log-form">
          <label>${t("log_task")} <input name="title" required maxlength="120"></label>
          <label>${t("log_every")} <input name="every_days" type="number" min="1"></label>
          <button type="submit">${t("log_add")}</button>
        </form>
        ${list(tasks, (k) => `<li class="${k.overdue ? "task-overdue" : ""}"><b>${escapeHtml(k.title)}</b>
          · <span class="muted">${k.overdue ? t("log_overdue") : t("log_due_on").replace("{d}", fmtDateTime(k.due_on))}</span>
          <button class="btn-secondary task-done" data-id="${k.id}">${t("log_done")}</button></li>`)}
      </div>
      <div class="log-card">
        <h3>${t("nur_title")}</h3>
        <form id="tray-form" class="log-form">
          <label>${t("log_crop")} <input name="crop_name" required maxlength="64" value="${escapeHtml(cropName)}"></label>
          <label>${t("nur_seeds")} <input name="seeds" type="number" min="1" required></label>
          <label>${t("nur_days")} <input name="days_to_transplant" type="number" min="1" max="180" value="14" required></label>
          <button type="submit">${t("log_add")}</button>
        </form>
        ${list(trays, (s) => `<li><b>${escapeHtml(s.crop_name)}</b> · ${t("nur_n").replace("{n}", s.seeds)}${s.germinated == null ? "" : ` · ${t("nur_up").replace("{p}", s.germination_percent)} · ${t("nur_left").replace("{n}", s.seedlings_left)}`}
          <span class="muted">${new Date(s.ready_on) <= new Date() ? `<b>${t("nur_ready")}</b>` : t("nur_due").replace("{d}", fmtDateTime(s.ready_on))}</span>
          <button class="btn-secondary tray-count" data-id="${s.id}">${t("nur_count")}</button>
          ${s.seedlings_left ? `<button class="btn-secondary tray-plant" data-id="${s.id}" data-left="${s.seedlings_left}">${t("nur_plant")}</button>` : ""}
          <button class="btn-secondary tray-discard" data-id="${s.id}">${t("nur_discard")}</button></li>`)}
        ${plan.length ? `<h4>${t("nur_plan")}</h4>${list(plan, (p) => `<li class="${p.late ? "task-overdue" : ""}"><b>${escapeHtml(p.crop_name)}</b> · ${(p.seeds == null ? t("nur_sow_unknown") : t("nur_sow").replace("{n}", p.seeds)).replace("{d}", fmtDay(p.sow_by))}
          <span class="muted">${escapeHtml(t("nur_for").replace("{b}", () => p.buyer))}${p.late ? ` · <b>${t("nur_late")}</b>` : ""}</span>
          ${p.seeds == null ? "" : `<button class="btn-secondary plan-sow" data-crop="${escapeHtml(p.crop_name)}" data-seeds="${p.seeds}" data-days="${p.days_to_transplant}">${t("nur_sow_now")}</button>`}</li>`)}` : ""}
        ${germination.length ? `<h4>${t("nur_rates")}</h4>${list(germination, (g) => `<li>${escapeHtml(g.crop_name)} · <b>${t("nur_up").replace("{p}", g.germination_percent)}</b>
          <span class="muted">${t("nur_n").replace("{n}", g.seeds)}</span></li>`)}` : ""}
      </div>
      <div class="log-card">
        <h3>${t("log_batches")}</h3>
        <form id="batch-form" class="log-form">
          <label>${t("log_crop")} <input name="crop_name" required value="${escapeHtml(cropName)}"></label>
          <label>${t("log_plants")} <input name="plants" type="number" min="1" required></label>
          <label>${t("log_days")} <input name="days_to_harvest" type="number" min="1" value="45" required></label>
          <button type="submit">${t("log_add")}</button>
        </form>
        ${list(growing, (b) => `<li><b>${escapeHtml(b.crop_name)}</b> × ${b.plants} · ${t("stage")[b.stage] || b.stage}
          · <span class="muted">${t("log_left").replace("{n}", b.days_left)}${b.plants_lost ? ` · ${t("loss_alive").replace("{p}", b.survival_percent)}` : ""}${expectedKg[b.id] == null ? "" : ` · ${t("fc_kg").replace("{kg}", expectedKg[b.id])}`}</span>
          <button class="btn-secondary batch-loss" data-id="${b.id}">${t("loss_btn")}</button>
          <button class="btn-secondary batch-done" data-id="${b.id}">${t("log_mark_done")}</button></li>`)}
        ${done.length ? `<h4>${t("log_past")}</h4>${list(done, (b) => `<li>${escapeHtml(b.crop_name)} × ${b.plants}
          · ${b.harvested_kg} kg${b.grams_per_plant ? ` · <b>${t("log_gpp").replace("{g}", b.grams_per_plant)}</b>` : ""}</li>`)}` : ""}
      </div>
      <div class="log-card">
        <h3>${t("ord_title")}</h3>
        <form id="order-form" class="log-form">
          <label>${t("fin_buyer")} <input name="buyer" required maxlength="120"></label>
          <label>${t("log_crop")} <input name="crop_name" required maxlength="64" value="${escapeHtml(cropName)}"></label>
          <label>${t("log_kg")} <input name="quantity_kg" type="number" step="0.1" min="0.1" required></label>
          <label>${t("fin_amount")} <input name="amount" type="number" min="0" required></label>
          <label>${t("ord_due")} <input name="due_on" type="date" required></label>
          <button type="submit">${t("ord_take")}</button>
        </form>
        ${list(orders, (o) => `<li class="${o.overdue ? "task-overdue" : ""}"><b>${escapeHtml(o.buyer)}</b> · ${o.quantity_kg} kg ${escapeHtml(o.crop_name)} · ${xaf(o.amount)}
          <span class="muted">${t(o.overdue ? "ord_late" : "ord_by").replace("{d}", fmtDay(o.due_on))}${shortKg[o.id] == null ? "" : ` · ${shortKg[o.id] ? t("ord_short").replace("{kg}", shortKg[o.id]) : t("ord_ok")}`}</span>
          <button class="btn-secondary order-act" data-id="${o.id}" data-act="deliver" data-ask="ord_done_q">${t("ord_done")}</button>
          <button class="btn-secondary order-act" data-id="${o.id}" data-act="cancel" data-ask="ord_cancel_q">${t("ord_cancel")}</button></li>`)}
        ${buyers.length ? `<h4>${t("by_title")}</h4>${list(buyers, (b) => `<li><b>${escapeHtml(b.name)}</b> · ${t("by_line").replace("{n}", b.sales).replace("{kg}", b.kg).replace("{x}", xaf(b.spent))}
          <span class="muted">${b.last_bought ? t("by_last").replace("{d}", fmtDateTime(b.last_bought)) : ""}${b.open_orders ? `${b.last_bought ? " · " : ""}${t("by_open").replace("{n}", b.open_orders).replace("{kg}", b.open_kg)}` : ""}</span></li>`)}` : ""}
        <datalist id="buyer-names">${buyers.map((b) => `<option value="${escapeHtml(b.name)}">`).join("")}</datalist>
      </div>
      <div class="log-card">
        <h3>${t("fin_title")}</h3>
        <p>${t("fin_rev")}: <b>${xaf(money.revenue)}</b> · ${t("fin_cost")}: <b>${xaf(money.costs)}</b><br>
          ${t("fin_profit")}: <b class="${money.profit < 0 ? "neg" : "pos"}">${xaf(money.profit)}</b></p>
        <form id="sale-form" class="log-form">
          <label>${t("log_crop")} <input name="crop_name" required value="${escapeHtml(cropName)}"></label>
          <label>${t("log_kg")} <input name="quantity_kg" type="number" step="0.1" min="0.1" required></label>
          <label>${t("fin_amount")} <input name="amount" type="number" min="0" required></label>
          <label>${t("fin_buyer")} <input name="buyer" maxlength="120" list="buyer-names"></label>
          <button type="submit">${t("fin_sale")}</button>
        </form>
        <form id="cost-form" class="log-form">
          <select name="category" aria-label="category">${Object.entries(t("fin_cat")).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
          <label>${t("fin_amount")} <input name="amount" type="number" min="1" required></label>
          <button type="submit">${t("fin_spend")}</button>
        </form>
      </div>
      <div class="log-card">
        <h3>${t("log_stock")}</h3>
        <form id="stock-form" class="log-form">
          <label>${t("log_item")} <input name="name" required maxlength="64"></label>
          <label>${t("log_qty")} <input name="quantity" type="number" step="any" min="0" required></label>
          <select name="unit" aria-label="unit"><option>ml</option><option>l</option><option>g</option><option>kg</option><option>pcs</option></select>
          <label>${t("log_reorder")} <input name="reorder_level" type="number" step="any" min="0" value="0"></label>
          <button type="submit">${t("log_add")}</button>
        </form>
        ${list(stock, (i) => `<li class="${i.low ? "task-overdue" : ""}"><b>${escapeHtml(i.name)}</b> · ${i.quantity} ${i.unit}
          ${i.low ? `<span class="muted">(${t("log_low")})</span>` : ""}
          <button class="btn-secondary stock-add" data-id="${i.id}">${t("log_restock")}</button></li>`)}
      </div>
      <div class="log-card">
        <h3>${t("log_harvests")}</h3>
        ${withholding.map((w) => `<p class="notice error">${escapeHtml(t("wh_banner").replace("{t}", () => w.treatment).replace("{d}", fmtDay(w.safe_on)))}</p>`).join("")}
        <form id="harvest-form" class="log-form">
          <label>${t("log_crop")} <input name="crop_name" required value="${escapeHtml(cropName)}"></label>
          <label>${t("log_kg")} <input name="quantity_kg" type="number" step="0.1" min="0.1" required></label>
          <label>${t("hv_waste")} <input name="waste_kg" type="number" step="0.1" min="0" value="0"></label>
          ${growing.length ? `<select name="batch_id" aria-label="${t("hv_batch")}"><option value="">${t("hv_none")}</option>${growing.map((b) => `<option value="${b.id}">${escapeHtml(t("hv_opt").replace("{c}", () => b.crop_name).replace("{n}", b.plants).replace("{d}", fmtDateTime(b.planted_on)))}</option>`).join("")}</select>` : ""}
          <button type="submit">${t("log_add")}</button>
        </form>
        ${list(harvests, (h) => `<li>${fmtDateTime(h.harvested_on)} · ${escapeHtml(h.crop_name)} · <b>${h.quantity_kg} kg</b>${h.waste_kg ? ` <span class="muted">${t("hv_wasted").replace("{kg}", h.waste_kg)}</span>` : ""}</li>`)}
      </div>
      <div class="log-card">
        <h3>${t("log_dosings")}</h3>
        <form id="dosing-form" class="log-form">
          <label>${t("log_product")} <input name="product" required></label>
          <label>${t("log_amount")} <input name="amount" type="number" step="0.1" min="0.1" required></label>
          <select name="unit" aria-label="unit"><option>ml</option><option>l</option><option>g</option><option>kg</option></select>
          <button type="submit">${t("log_add")}</button>
        </form>
        ${list(dosings, (d) => `<li>${fmtDateTime(d.dosed_at)} · ${escapeHtml(d.product)} · <b>${d.amount} ${d.unit}</b></li>`)}
      </div>
      <div class="log-card">
        <h3>${t("iss_title")}</h3>
        <form id="issue-form" class="log-form">
          <label>${t("iss_name")} <input name="name" required maxlength="64"></label>
          <select name="kind" aria-label="${t("iss_kind_l")}">${Object.entries(t("iss_kind")).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
          <select name="severity" aria-label="${t("iss_sev_l")}">${Object.entries(t("iss_sev")).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
          <label>${t("iss_plants")} <input name="plants_affected" type="number" min="1" required></label>
          <button type="submit">${t("log_add")}</button>
        </form>
        ${list(issues, (i) => `<li class="${i.severity === 3 ? "task-overdue" : ""}"><b>${escapeHtml(i.name)}</b> · ${t("iss_kind")[i.kind] || i.kind}
          · ${t("iss_sev")[i.severity]} · ${t("iss_n").replace("{n}", i.plants_affected)}
          <span class="muted">${fmtDateTime(i.found_at)}${i.treatment ? ` · ${escapeHtml(t("iss_treated").replace("{t}", () => i.treatment))}` : ""}</span>
          <button class="btn-secondary issue-treat" data-id="${i.id}">${t("iss_treat")}</button>
          <button class="btn-secondary issue-resolve" data-id="${i.id}">${t("iss_resolve")}</button></li>`)}
      </div>
      <div class="log-card">
        <h3>${t("rc_title")}</h3>
        ${recipes.map((r) => `<form class="log-form recipe-mix" data-id="${r.id}">
          <b>${escapeHtml(r.name)}</b>
          <label>${t("rc_litres")} <input name="litres" type="number" step="1" min="1" required></label>
          <button type="submit">${t("rc_show")}</button>
          <button type="button" class="btn-secondary recipe-delete">${t("rc_delete")}</button>
          <div class="recipe-out muted"></div></form>`).join("")}
        <form id="recipe-form" class="log-form">
          <label>${t("rc_name")} <input name="name" required maxlength="64"></label>
          <label>${t("rc_items")} <textarea name="items" rows="3" required placeholder="${t("rc_items_ph")}"></textarea></label>
          <button type="submit">${t("rc_save")}</button>
        </form>
      </div>
      <div class="log-card">
        <h3>${t("ls_title")}</h3>
        <form id="lesson-form" class="log-form">
          <label>${t("ls_topic")} <input name="topic" required maxlength="120"></label>
          <label>${t("ls_learners")} <input name="learners" type="number" min="1" required></label>
          <label>${t("ls_group")} <input name="group_name" maxlength="64"></label>
          <button type="submit">${t("log_add")}</button>
        </form>
        ${list(lessons, (l) => `<li>${fmtDay(l.held_on)} · <b>${escapeHtml(l.topic)}</b> · ${t("ls_n").replace("{n}", l.learners)}${l.group_name ? ` <span class="muted">${escapeHtml(l.group_name)}</span>` : ""}</li>`)}
      </div>
      <div class="log-card">
        <h3>${t("wrk_title")}</h3>
        ${workSum.hours ? `<p class="muted">${t("wrk_sum").replace("{h}", workSum.hours)}${workSum.hours_per_kg == null ? "" : ` · ${t("wrk_perkg").replace("{v}", workSum.hours_per_kg)}`}</p>` : ""}
        <form id="work-form" class="log-form">
          <label>${t("wrk_who")} <input name="worker" required maxlength="120"></label>
          <select name="job" aria-label="${t("wrk_job_l")}">${Object.entries(t("wrk_job")).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
          <label>${t("wrk_hours")} <input name="hours" type="number" step="0.25" min="0.25" max="24" required></label>
          <label>${t("wrk_pay")} <input name="pay" type="number" min="0"></label>
          <button type="submit">${t("log_add")}</button>
        </form>
        ${list(work, (w) => `<li>${fmtDay(w.worked_on)} · <b>${escapeHtml(w.worker)}</b> · ${t("wrk_job")[w.job] || w.job} · ${w.hours} h</li>`)}
      </div>
      <div class="log-card">
        <h3>${t("upk_title")}</h3>
        <form id="kit-form" class="log-form">
          <label>${t("upk_name")} <input name="name" required maxlength="120"></label>
          <select name="kind" aria-label="${t("upk_kind_l")}">${Object.entries(t("upk_kind")).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
          <label>${t("upk_every")} <input name="service_every_days" type="number" min="1" max="3650"></label>
          <button type="submit">${t("log_add")}</button>
        </form>
        ${list(kit, (k) => `<li class="${k.status === "broken" || k.service_due ? "task-overdue" : ""}"><b>${escapeHtml(k.name)}</b> · ${t("upk_kind")[k.kind] || k.kind}
          <span class="muted">${k.status === "broken" ? escapeHtml(t("upk_broken").replace("{f}", () => k.fault)) : k.next_service_on ? t(k.service_due ? "upk_due" : "upk_next").replace("{d}", fmtDay(k.next_service_on)) : ""}</span>
          <button class="btn-secondary kit-service" data-id="${k.id}">${t("upk_service")}</button>
          ${k.status === "broken" ? "" : `<button class="btn-secondary kit-break" data-id="${k.id}">${t("upk_break")}</button>`}
          <button class="btn-secondary kit-retire" data-id="${k.id}">${t("upk_retire")}</button></li>`)}
      </div>
      <div class="log-card">
        <h3>${t("log_water")}</h3>
        ${waterSum.litres_per_kg != null ? `<p class="muted">${t("log_lpk").replace("{v}", waterSum.litres_per_kg)}</p>` : ""}
        <form id="water-form" class="log-form">
          <label>${t("log_litres")} <input name="litres" type="number" step="1" min="1" required></label>
          <button type="submit">${t("log_add")}</button>
        </form>
        ${list(water, (w) => `<li>${fmtDateTime(w.topped_on)} · <b>${w.litres} L</b></li>`)}
      </div>
    </div>`;
  const submit = (formId, path, numeric) => {
    el.querySelector(formId).addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = Object.fromEntries(new FormData(e.target));
      body[numeric] = Number(body[numeric]);
      if ("waste_kg" in body) body.waste_kg = Number(body.waste_kg) || 0;
      if (!body.batch_id) delete body.batch_id;
      try {
        const saved = await api(`/sites/${siteId}/${path}`, { method: "POST", body: JSON.stringify(body) });
        if (saved.unsafe_until) alert(t("wh_picked").replace("{d}", fmtDay(saved.unsafe_until)));
        renderFarmLog(el, siteId, cropName);
      } catch (err) { alert(err.message); }
    });
  };
  submit("#harvest-form", "harvests", "quantity_kg");
  submit("#water-form", "water", "litres");
  el.querySelector("#batch-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target));
    body.plants = Number(body.plants); body.days_to_harvest = Number(body.days_to_harvest);
    try {
      await api(`/sites/${siteId}/batches`, { method: "POST", body: JSON.stringify(body) });
      renderFarmLog(el, siteId, cropName);
    } catch (err) { alert(err.message); }
  });
  const money2 = (formId, path, numeric) => el.querySelector(formId).addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target));
    numeric.forEach((k) => { body[k] = Number(body[k]); });
    try {
      await api(`/sites/${siteId}/${path}`, { method: "POST", body: JSON.stringify(body) });
      renderFarmLog(el, siteId, cropName);
    } catch (err) { alert(err.message); }
  });
  el.querySelector("#sale-form").addEventListener("submit", (e) => {
    // An empty buyer is "not written down", not a customer called "".
    if (!e.target.elements.buyer.value.trim()) e.target.elements.buyer.disabled = true;
  }, { capture: true });
  money2("#sale-form", "sales", ["quantity_kg", "amount"]);
  money2("#cost-form", "costs", ["amount"]);
  el.querySelector("#kit-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target));
    body.service_every_days = body.service_every_days ? Number(body.service_every_days) : null;
    try {
      await api(`/sites/${siteId}/equipment`, { method: "POST", body: JSON.stringify(body) });
      renderFarmLog(el, siteId, cropName);
    } catch (err) { alert(err.message); }
  });
  el.querySelectorAll(".recipe-mix").forEach((form) => {
    const url = `/sites/${siteId}/recipes/${form.dataset.id}`;
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const litres = Number(form.elements.litres.value);
      const doses = await api(`${url}/mix?litres=${litres}`);
      const out = form.querySelector(".recipe-out");
      out.innerHTML = `<ul class="log-list">${doses.map((d) => `<li class="${d.enough === false ? "task-overdue" : ""}">${escapeHtml(d.product)} · <b>${d.amount} ${d.unit}</b>${d.enough === false ? ` · <b>${t("rc_short").replace("{n}", `${d.in_stock} ${d.unit}`)}</b>` : ""}</li>`).join("")}</ul>
        <button type="button" class="btn-secondary recipe-log">${t("rc_mix")}</button>`;
      out.querySelector(".recipe-log").addEventListener("click", async () => {
        try {
          await api(`${url}/mix`, { method: "POST", body: JSON.stringify({ litres }) });
        } catch (err) { alert(err.message); }
        renderFarmLog(el, siteId, cropName);
      });
    });
    form.querySelector(".recipe-delete").addEventListener("click", async () => {
      if (!confirm(t("rc_delete_q"))) return;
      try { await api(url, { method: "DELETE" }); } catch (err) { alert(err.message); }
      renderFarmLog(el, siteId, cropName);
    });
  });
  el.querySelector("#recipe-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    const items = [];
    for (const line of f.items.split("\n").map((l) => l.trim()).filter(Boolean)) {
      // "Part A 20 ml": the product is everything before the amount.
      const m = line.match(/^(.+?)\s+(\d+(?:[.,]\d+)?)\s*(ml|l|g|kg)?$/i);
      if (!m) { alert(t("rc_bad").replace("{l}", line)); return; }
      items.push({ product: m[1], per_10_litres: Number(m[2].replace(",", ".")), unit: (m[3] || "ml").toLowerCase() });
    }
    try {
      await api(`/sites/${siteId}/recipes`, { method: "POST", body: JSON.stringify({ name: f.name, items }) });
      renderFarmLog(el, siteId, cropName);
    } catch (err) { alert(err.message); }
  });
  el.querySelector("#lesson-form").addEventListener("submit", (e) => {
    if (!e.target.elements.group_name.value.trim()) e.target.elements.group_name.disabled = true;
  }, { capture: true });
  money2("#lesson-form", "lessons", ["learners"]);
  money2("#work-form", "work", ["hours", "pay"]);
  money2("#order-form", "orders", ["quantity_kg", "amount"]);
  money2("#tray-form", "trays", ["seeds", "days_to_transplant"]);
  money2("#issue-form", "issues", ["severity", "plants_affected"]);
  el.querySelector("#stock-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    f.quantity = Number(f.quantity); f.reorder_level = Number(f.reorder_level || 0);
    try {
      await api(`/sites/${siteId}/stock`, { method: "POST", body: JSON.stringify(f) });
      renderFarmLog(el, siteId, cropName);
    } catch (err) { alert(err.message); }
  });
  el.querySelectorAll(".stock-add").forEach((b) => b.addEventListener("click", async () => {
    const delta = Number(prompt(t("log_restock_q")));
    if (!delta) return;
    await api(`/sites/${siteId}/stock/${b.dataset.id}/adjust`, { method: "POST", body: JSON.stringify({ delta }) });
    renderFarmLog(el, siteId, cropName);
  }));
  el.querySelectorAll(".order-act").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm(t(b.dataset.ask))) return;
    try {
      await api(`/sites/${siteId}/orders/${b.dataset.id}/${b.dataset.act}`, { method: "POST" });
    } catch (err) { alert(err.message); }
    renderFarmLog(el, siteId, cropName);
  }));
  const kitAction = async (id, action, body) => {
    try {
      await api(`/sites/${siteId}/equipment/${id}/${action}`, { method: "POST", body: JSON.stringify(body || {}) });
    } catch (err) { alert(err.message); }
    renderFarmLog(el, siteId, cropName);
  };
  el.querySelectorAll(".kit-service").forEach((b) => b.addEventListener("click", () => {
    const work = (prompt(t("upk_service_q")) || "").trim();
    if (!work) return;
    const cost = Math.round(Number(prompt(t("upk_cost_q")))) || null;
    kitAction(b.dataset.id, "services", { work, cost });
  }));
  el.querySelectorAll(".kit-break").forEach((b) => b.addEventListener("click", () => {
    const fault = (prompt(t("upk_break_q")) || "").trim();
    if (fault) kitAction(b.dataset.id, "broken", { fault });
  }));
  el.querySelectorAll(".kit-retire").forEach((b) => b.addEventListener("click", () => {
    if (confirm(t("upk_retire_q"))) kitAction(b.dataset.id, "retire");
  }));
  el.querySelectorAll(".plan-sow").forEach((b) => b.addEventListener("click", async () => {
    const body = { crop_name: b.dataset.crop, seeds: Number(b.dataset.seeds), days_to_transplant: Number(b.dataset.days) };
    try {
      await api(`/sites/${siteId}/trays`, { method: "POST", body: JSON.stringify(body) });
    } catch (err) { alert(err.message); }
    renderFarmLog(el, siteId, cropName);
  }));
  const trayAction = async (id, action, body) => {
    try {
      await api(`/sites/${siteId}/trays/${id}/${action}`, { method: "POST", body: JSON.stringify(body || {}) });
    } catch (err) { alert(err.message); }
    renderFarmLog(el, siteId, cropName);
  };
  el.querySelectorAll(".tray-count").forEach((b) => b.addEventListener("click", () => {
    const answer = (prompt(t("nur_count_q")) || "").trim();  // 0 is a real answer: nothing came up
    if (/^\d+$/.test(answer)) trayAction(b.dataset.id, "germination", { germinated: Number(answer) });
  }));
  el.querySelectorAll(".tray-plant").forEach((b) => b.addEventListener("click", () => {
    const plants = Math.round(Number(prompt(t("nur_plant_q"), b.dataset.left)));
    if (!(plants > 0)) return;
    const days = Math.round(Number(prompt(t("nur_harvest_q"), "45")));
    if (days > 0) trayAction(b.dataset.id, "transplant", { plants, days_to_harvest: days });
  }));
  el.querySelectorAll(".tray-discard").forEach((b) => b.addEventListener("click", () => {
    if (confirm(t("nur_discard_q"))) trayAction(b.dataset.id, "discard");
  }));
  el.querySelectorAll(".issue-treat").forEach((b) => b.addEventListener("click", async () => {
    const treatment = (prompt(t("iss_treat_q")) || "").trim();
    if (!treatment) return;
    const withhold_days = Math.max(0, Math.round(Number(prompt(t("wh_q"), "0")) || 0));
    try {
      await api(`/sites/${siteId}/issues/${b.dataset.id}/treat`, { method: "POST", body: JSON.stringify({ treatment, withhold_days }) });
    } catch (err) { alert(err.message); }
    renderFarmLog(el, siteId, cropName);
  }));
  el.querySelectorAll(".issue-resolve").forEach((b) => b.addEventListener("click", async () => {
    try {
      await api(`/sites/${siteId}/issues/${b.dataset.id}/resolve`, { method: "POST" });
    } catch (err) { alert(err.message); }
    renderFarmLog(el, siteId, cropName);
  }));
  el.querySelector("#task-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    const body = { title: f.title };
    if (f.every_days) body.every_days = Number(f.every_days);
    await api(`/sites/${siteId}/tasks`, { method: "POST", body: JSON.stringify(body) });
    renderFarmLog(el, siteId, cropName);
  });
  el.querySelectorAll(".task-done").forEach((b) => b.addEventListener("click", async () => {
    await api(`/sites/${siteId}/tasks/${b.dataset.id}/complete`, { method: "POST" });
    renderFarmLog(el, siteId, cropName);
  }));
  el.querySelectorAll(".batch-loss").forEach((b) => b.addEventListener("click", async () => {
    const plants = Math.round(Number(prompt(t("loss_n"))));
    if (!(plants > 0)) return;
    const reason = (prompt(t("loss_why")) || "").trim() || null;
    try {
      await api(`/sites/${siteId}/batches/${b.dataset.id}/losses`, { method: "POST", body: JSON.stringify({ plants, reason }) });
    } catch (err) { alert(err.message); }
    renderFarmLog(el, siteId, cropName);
  }));
  el.querySelectorAll(".batch-done").forEach((b) => b.addEventListener("click", async () => {
    await api(`/sites/${siteId}/batches/${b.dataset.id}`, { method: "PATCH", body: JSON.stringify({ status: "harvested" }) });
    renderFarmLog(el, siteId, cropName);
  }));
  submit("#dosing-form", "dosings", "amount");
}

/** Your profile, password, sessions and API tokens. */
async function renderProfile(view) {
  const [user, sessions] = await Promise.all([api("/auth/me"), api("/auth/sessions")]);
  const hours = (sel) => [`<option value="">${t("pf_none")}</option>`]
    .concat([...Array(24).keys()].map((h) => `<option value="${h}" ${sel === h ? "selected" : ""}>${String(h).padStart(2, "0")}:00</option>`)).join("");
  view.innerHTML = `
    <h1 class="page-title">${t("profile")}</h1>
    <p class="page-sub">${escapeHtml(user.username)} · ${t("role")[user.role] || user.role}</p>
    <div class="section"><h2>${t("pf_details")}</h2>
      <form id="pf-form" class="log-form">
        <label>${t("pf_name")} <input name="name" value="${escapeHtml(user.name)}" required></label>
        <label>${t("pf_email")} <input name="email" type="email" value="${escapeHtml(user.email || "")}"></label>
        <label>${t("pf_lang")} <select name="language"><option value="en" ${user.language === "en" ? "selected" : ""}>English</option>
          <option value="fr" ${user.language === "fr" ? "selected" : ""}>Français</option></select></label>
        <label>${t("pf_quiet")} <span>${t("pf_from")} <select name="quiet_start">${hours(user.quiet_start)}</select>
          ${t("pf_to")} <select name="quiet_end">${hours(user.quiet_end)}</select></span></label>
        <button class="btn-secondary">${t("save")}</button>
      </form><div id="pf-msg" class="muted"></div>
    </div>
    <div class="section"><h2>${t("pf_password")}</h2>
      <form id="pw-form" class="log-form">
        <label>${t("pf_current")} <input name="current_password" type="password" autocomplete="current-password" required></label>
        <label>${t("pf_new")} <input name="new_password" type="password" autocomplete="new-password" minlength="8" required></label>
        <button class="btn-secondary">${t("save")}</button>
      </form><div id="pw-msg" class="muted"></div>
    </div>
    <div class="section"><h2>${t("pf_sessions")}</h2>
      <table class="table"><tbody>${sessions.filter((x) => !x.name).map((x) => `<tr>
        <td class="mono">${x.id}…</td><td class="muted">${fmtDateTime(x.created_at)}</td>
        <td>${x.current ? `<span class="muted">${t("pf_this")}</span>`
          : `<button class="btn-secondary sess-btn" data-id="${x.id}">${t("pf_signout")}</button>`}</td>
      </tr>`).join("")}</tbody></table>
    </div>
    <div class="section"><h2>${t("pf_tokens")}</h2>
      <table class="table"><tbody>${sessions.filter((x) => x.name).map((x) => `<tr>
        <td><b>${escapeHtml(x.name)}</b> <span class="mono muted">${x.id}…</span></td>
        <td class="muted">${x.expires_at ? t("pf_expires").replace("{d}", fmtDateTime(x.expires_at)) : t("pf_never")}</td>
        <td><button class="btn-secondary sess-btn" data-id="${x.id}">${t("pf_signout")}</button></td>
      </tr>`).join("")}</tbody></table>
      <form id="tok-form" class="log-form">
        <label>${t("pf_token_name")} <input name="name" required maxlength="64"></label>
        <button class="btn-secondary">${t("pf_token_new")}</button>
      </form>
    </div>`;

  document.getElementById("tok-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await api("/auth/tokens", { method: "POST", body: JSON.stringify({ name: new FormData(e.target).get("name"), days: 90 }) });
    prompt(t("pf_token_shown"), res.token);
    renderProfile(view);
  });

  document.getElementById("pf-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    const body = { name: f.name, language: f.language };
    if (f.email) body.email = f.email;
    if (f.quiet_start !== "" && f.quiet_end !== "") {
      body.quiet_start = Number(f.quiet_start); body.quiet_end = Number(f.quiet_end);
    }
    const msg = document.getElementById("pf-msg");
    try {
      me = await api("/auth/me", { method: "PATCH", body: JSON.stringify(body) });
      localStorage.setItem("vb_me", JSON.stringify(me));
      document.getElementById("whoami").textContent = me.name;
      msg.textContent = t("pf_saved");
    } catch (err) { msg.textContent = err.message; }
  });
  document.getElementById("pw-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = document.getElementById("pw-msg");
    try {
      await api("/auth/password", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(e.target))) });
      e.target.reset(); msg.textContent = t("pf_saved");
    } catch (err) { msg.textContent = err.message; }
  });
  view.querySelectorAll(".sess-btn").forEach((b) => b.addEventListener("click", async () => {
    await api(`/auth/sessions/${b.dataset.id}`, { method: "DELETE" });
    renderProfile(view);
  }));
}

/** Alert response times and trend warnings across sites. */
async function renderAnalytics(view) {
  const rows = await api("/analytics/alerts?days=30");
  const mins = (v) => (v == null ? "—" : `${v} ${t("an_min")}`);
  view.innerHTML = `
    <h1 class="page-title">${t("an_title")}</h1>
    <p class="page-sub">${t("an_sub")}</p>
    ${rows.length ? `
    <table class="data-table">
      <thead><tr><th>${t("an_site")}</th><th>${t("an_alerts")}</th><th>${t("an_acked")}</th>
        <th>${t("an_mtta")}</th><th>${t("an_mttr")}</th></tr></thead>
      <tbody>${rows.map((r) => `<tr><td><a href="#/site/${r.site_id}">${escapeHtml(r.site_name)}</a></td>
        <td>${r.alerts}</td><td>${r.acknowledged}</td><td>${mins(r.mtta_minutes)}</td>
        <td>${mins(r.mttr_minutes)}</td></tr>`).join("")}</tbody>
    </table>` : `<p class="muted">${t("an_none")}</p>`}`;
}

/** The alert ribbon for the most urgent live alert, or nothing when all is well. */
function buildRibbon(alerts) {
  const live = alerts.filter((a) =>
    ["alert_raised", "notification_sent", "acknowledged", "watch"].includes(a.state));
  if (live.length === 0) return "";
  // Priority: an un-acknowledged alarm needs a human now; a fix in progress
  // outranks a mere Watch because it's the one the farm view is animating.
  const rank = (a) => (["alert_raised", "notification_sent"].includes(a.state) ? 0
    : a.state === "acknowledged" ? 1 : 2);
  const worst = [...live].sort((a, b) => rank(a) - rank(b))[0];
  const cls = rank(worst) === 0 ? "red" : rank(worst) === 1 ? "blue" : "amber";
  const verb = cls === "red" ? t("ribbon_alert")
    : cls === "blue" ? t("ribbon_fixing") : t("ribbon_watch");
  const canAck = worst.state === "notification_sent" &&
    (me.role === "admin" || me.role === "coordinator" || me.site_id === worst.site_id);
  return `
    <div class="alert-ribbon ${cls}" data-alert-id="${worst.id}">
      <strong>${t("param")[worst.parameter]}</strong>
      <span>${worst.trigger_value} (${t("target")} ${worst.band_min}–${worst.band_max}) — ${verb}</span>
      <span class="state-pill ${worst.state}">${t("state")[worst.state]}</span>
      ${canAck ? `<button class="ack-btn">${t("acknowledge")}</button>` : ""}
    </div>`;
}

/** Hook up the ribbon's acknowledge button. */
function wireRibbon(view, refresh) {
  const btn = view.querySelector(".alert-ribbon .ack-btn");
  if (!btn) return;
  btn.addEventListener("click", async () => {
    const id = view.querySelector(".alert-ribbon").dataset.alertId;
    // Instant feedback so a slow host doesn't feel unresponsive.
    btn.disabled = true;
    btn.textContent = t("acknowledging");
    try {
      await api(`/alerts/${id}/ack`, { method: "POST" });
    } finally {
      refresh();
    }
  });
}

/* ---------------- alerts view ---------------- */

/** The alerts page with filters and acknowledge/close actions. */
async function renderAlerts(view) {
  const all = await api("/alerts?limit=100");
  const active = all.filter((a) =>
    ["watch", "alert_raised", "notification_sent", "acknowledged"].includes(a.state));
  const past = all.filter((a) => ["resolved", "closed"].includes(a.state));

  const canClose = me.role === "admin" || me.role === "coordinator";

  const row = (a, showAction) => {
    const canAck = a.state === "notification_sent" &&
      (canClose || me.site_id === a.site_id);
    const canCloseThis = canClose && a.state === "resolved";
    let action = "";
    if (showAction && canAck) action = `<button class="link-btn" data-ack="${a.id}">${t("acknowledge")}</button>`;
    else if (showAction && canCloseThis) action = `<button class="link-btn" data-close="${a.id}">${t("close")}</button>`;
    return `<tr>
      <td>${escapeHtml(a.site_name || a.site_id)}</td>
      <td>${t("param")[a.parameter]}</td>
      <td>${a.trigger_value} <span class="muted">(${a.band_min}–${a.band_max})</span></td>
      <td><span class="state-pill ${a.state}">${t("state")[a.state]}</span></td>
      <td class="muted">${fmtDateTime(a.created_at)}</td>
      <td>${action}</td>
    </tr>`;
  };

  const table = (rows) => `
    <div class="table-scroll"><table class="table">
      <thead><tr>
        <th>${t("col_site")}</th><th>${t("col_param")}</th><th>${t("col_value")}</th>
        <th>${t("col_state")}</th><th>${t("col_when")}</th><th>${t("col_action")}</th>
      </tr></thead>
      <tbody>${rows}</tbody>
    </table></div>`;

  view.innerHTML = `
    <h1 class="page-title">${t("alerts_title")}</h1>
    <p class="page-sub">${t("alerts_sub")}</p>
    <div class="section">
      <h2>${t("active_section")}</h2>
      ${active.length ? table(active.map((a) => row(a, true)).join(""))
        : `<p class="empty">${t("none_active")}</p>`}
    </div>
    <div class="section">
      <h2>${t("history_section")}</h2>
      ${past.length ? table(past.map((a) => row(a, true)).join("")) : `<p class="empty">—</p>`}
    </div>`;

  view.querySelectorAll("[data-ack]").forEach((b) =>
    b.addEventListener("click", async () => {
      b.disabled = true; b.textContent = t("acknowledging");
      try { await api(`/alerts/${b.dataset.ack}/ack`, { method: "POST" }); }
      finally { renderAlerts(view); }
    }));
  view.querySelectorAll("[data-close]").forEach((b) =>
    b.addEventListener("click", async () => {
      b.disabled = true; b.textContent = "…";
      try { await api(`/alerts/${b.dataset.close}/close`, { method: "POST" }); }
      finally { renderAlerts(view); }
    }));
}

/* ---------------- USSD simulator ---------------- */

// The phone's language is the *operator profile's* language (a feature
// phone has no dashboard toggle), so the demo defaults to an operator who
// matches the current UI language — English UI dials as Aissatou (en),
// French UI as Falmata (fr).
const USSD_DEMO_OPERATORS = [
  { phone: "+237650000001", label: "Aissatou · EN · GSS Maroua", lang: "en" },
  { phone: "+237650000002", label: "Falmata · FR · Makabay", lang: "fr" },
];

/** The USSD phone simulator. */
function renderUssd(view) {
  const defaultOp = USSD_DEMO_OPERATORS.find((o) => o.lang === lang) || USSD_DEMO_OPERATORS[0];
  view.innerHTML = `
    <h1 class="page-title">${t("ussd_title")}</h1>
    <p class="page-sub">${t("ussd_sub")}</p>
    <div class="ussd-wrap">
      <div class="phone">
        <p class="ussd-pick-label">${t("ussd_pick")}</p>
        <div class="role-chips ussd-ops">
          ${USSD_DEMO_OPERATORS.map((o) =>
            `<button class="chip ${o.phone === defaultOp.phone ? "active" : ""}"
                     data-phone="${o.phone}">${o.label}</button>`).join("")}
        </div>
        <div class="phone-screen" id="ussd-screen">*384#</div>
        <div class="phone-input">
          <input id="ussd-phone" placeholder="${defaultOp.phone}" value="${defaultOp.phone}">
        </div>
        <div class="keypad" id="ussd-keypad"></div>
        <div class="phone-actions">
          <button class="dial-btn" id="ussd-dial">${t("dial")}</button>
          <button class="send-btn" id="ussd-send">${t("send")}</button>
          <button class="end-btn" id="ussd-end">${t("end_call")}</button>
        </div>
      </div>
      <div class="ussd-side">
        <h2>${t("ussd_hint_title")}</h2>
        <p>${t("ussd_hint")}</p>
        <br><p>${t("ussd_hint2")}</p>
        <br><p class="muted">${t("ussd_lang_note")}</p>
      </div>
    </div>`;

  const screen = document.getElementById("ussd-screen");
  const keypad = document.getElementById("ussd-keypad");
  let sessionKeys = [];   // accumulated presses this session
  let pending = "";       // digits typed since last Send
  let sessionActive = false;

  view.querySelectorAll(".ussd-ops .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.getElementById("ussd-phone").value = chip.dataset.phone;
      view.querySelectorAll(".ussd-ops .chip").forEach((c) =>
        c.classList.toggle("active", c === chip));
      sessionActive = false; sessionKeys = []; pending = "";
      screen.textContent = "*384#";
    });
  });

  ["1","2","3","4","5","6","7","8","9","*","0","#"].forEach((k) => {
    const b = document.createElement("button");
    b.textContent = k;
    b.addEventListener("click", () => {
      if (!sessionActive) return;
      pending += k;
      screen.textContent += k;
    });
    keypad.appendChild(b);
  });

  /** Send the keys pressed so far and show the reply. */
  async function callUssd() {
    const phone = document.getElementById("ussd-phone").value.trim();
    const text = sessionKeys.join("*");
    try {
      const res = await api("/ussd", { method: "POST", body: JSON.stringify({ phone, text }) });
      screen.textContent = res.message;
      if (res.end) { sessionActive = false; screen.textContent += "\n\n" + t("session_ended"); }
    } catch (e) {
      screen.textContent = "Network error: " + e.message;
      sessionActive = false;
    }
  }

  document.getElementById("ussd-dial").addEventListener("click", () => {
    sessionKeys = []; pending = ""; sessionActive = true;
    callUssd();
  });
  document.getElementById("ussd-send").addEventListener("click", () => {
    if (!sessionActive || pending === "") return;
    sessionKeys.push(pending);
    pending = "";
    callUssd();
  });
  document.getElementById("ussd-end").addEventListener("click", () => {
    sessionActive = false; sessionKeys = []; pending = "";
    screen.textContent = "*384#";
  });
}

/* ---------------- admin ---------------- */

/** True while the account is inside a lockout window. */
function isLocked(user) {
  return user.locked_until && new Date(user.locked_until) > new Date();
}

/** The admin page: sites, users, nodes, webhooks, crops, outbox and audit trail. */
async function renderAdmin(view) {
  if (me.role !== "admin") { view.innerHTML = `<p class="empty">${t("admin_only")}</p>`; return; }

  const [sites, crops, users, outbox, audit, health, allSites, hooks] = await Promise.all([
    api("/sites"), api("/crops"), api("/admin/users"),
    api("/notifications/outbox?limit=40"), api("/admin/audit?limit=60"), api("/admin/health"),
    api("/sites?include_inactive=true"), api("/admin/webhooks"),
  ]);

  const cropOpts = crops.map((c) => `<option value="${c.crop_name}">${c.crop_name}</option>`).join("");
  const siteOpts = sites.map((s) => `<option value="${s.id}">${escapeHtml(s.name)}</option>`).join("");

  view.innerHTML = `
    <h1 class="page-title">${t("admin_title")}</h1>
    <p class="page-sub">${t("admin_sub")}</p>

    <div class="section">
      <h2>${t("register_site")}</h2>
      <form id="site-form">
        <div class="form-grid">
          <input name="name" placeholder="${t("site_name")}" required>
          <input name="location" placeholder="${t("location")}" required>
          <select name="site_type"><option value="school">${t("school")}</option>
            <option value="community">${t("community")}</option></select>
          <select name="crop_name">${cropOpts}</select>
          <select name="connectivity"><option value="wifi">Wi-Fi</option><option value="gsm">GSM</option></select>
        </div>
        <button class="btn-secondary">${t("create")}</button>
        <div id="site-form-msg"></div>
      </form>
    </div>

    <div class="section">
      <h2>${t("wh_title")}</h2>
      <p class="page-sub">${t("wh_sub")}</p>
      <table class="table"><tbody>${hooks.map((h) => `<tr><td class="mono">${escapeHtml(h.url)}</td>
        <td class="muted">${t("wh_status")}: ${h.last_status ?? "—"}</td>
        <td><button class="btn-secondary wh-del" data-id="${h.id}">✕</button></td></tr>`).join("")}</tbody></table>
      <form id="wh-form" class="filter-row">
        <input name="url" type="url" placeholder="https://…" pattern="https://.*" required>
        <button class="btn-secondary">${t("wh_add")}</button>
      </form>
    </div>

    <div class="section">
      <h2>${t("crops_manage")}</h2>
      <div class="table-scroll"><table class="table"><tbody>
      ${crops.map((c) => `<tr>
        <td><b>${escapeHtml(c.crop_name)}</b></td>
        <td class="muted">pH ${c.ph_min}–${c.ph_max} · EC ${c.ec_min}–${c.ec_max} · ${c.water_temp_min}–${c.water_temp_max} °C</td>
        <td>${c.organisation_id ? `<button class="btn-secondary crop-del" data-crop="${c.id}">✕</button>`
          : `<span class="muted">${t("crop_builtin")}</span>`}</td>
      </tr>`).join("")}
      </tbody></table></div>
      <form id="crop-form" class="filter-row">
        <input name="crop_name" placeholder="${t("crop_new")}" required maxlength="64">
        <label class="muted">${t("crop_based_on")} <select name="base">${cropOpts}</select></label>
        <button class="btn-secondary">${t("create")}</button>
      </form>
      <div id="crop-msg"></div>
    </div>

    <div class="section">
      <h2>${t("sites_manage")}</h2>
      <div class="table-scroll"><table class="table"><tbody>
      ${allSites.map((s) => `<tr>
        <td><a href="#/site/${s.id}">${escapeHtml(s.name)}</a>${s.active ? "" : ` <span class="muted">(${t("inactive")})</span>`}</td>
        <td class="muted">${escapeHtml(s.location)}</td>
        <td><button class="btn-secondary site-toggle" data-site="${s.id}" data-active="${s.active}">
          ${s.active ? t("deactivate") : t("reactivate")}</button></td>
      </tr>`).join("")}
      </tbody></table></div>
    </div>

    <div class="section">
      <h2>${t("thresholds")}</h2>
      <div class="filter-row">
        <select id="th-site">${siteOpts}</select>
      </div>
      <form id="th-form"><div class="th-grid" id="th-fields"></div>
        <button class="btn-secondary">${t("save")}</button>
        <div id="th-msg"></div>
      </form>
    </div>

    <div class="section">
      <h2>${t("node_health")}</h2>
      <div class="table-scroll"><table class="table"><thead><tr>
        <th>${t("col_site")}</th><th>${t("col_node")}</th><th>${t("connectivity")}</th><th>${t("col_seen")}</th>
        <th>${t("col_battery")}</th><th>${t("col_signal")}</th><th>${t("col_fw")}</th><th></th><th></th>
      </tr></thead><tbody>
      ${health.map((h) => `<tr>
        <td>${escapeHtml(h.site_name)}</td>
        <td>${escapeHtml(h.label || "")}<br><span class="mono muted">${h.node_id.slice(0, 8)}</span></td>
        <td>${h.connectivity}</td>
        <td class="muted">${fmtDateTime(h.last_seen)}</td>
        <td>${h.battery_pct == null ? "—" : `${h.battery_pct}%`}</td>
        <td>${h.rssi_dbm == null ? "—" : `${h.rssi_dbm} dBm`}</td>
        <td class="mono">${escapeHtml(h.firmware || "—")}</td>
        <td><span class="online-dot ${h.online ? "on" : "off"}"></span>${h.online ? t("online") : t("offline")}</td>
        <td><button class="btn-secondary key-btn" data-site="${h.site_id}" data-node="${h.node_id}">${t("issue_key")}</button>
          <a class="btn-secondary" href="#/label/${h.site_id}/${h.node_id}">${t("node_label")}</a></td>
      </tr>`).join("")}
      </tbody></table></div>
    </div>

    <div class="section">
      <h2>${t("operators")}</h2>
      <div class="table-scroll"><table class="table"><thead><tr>
        <th>${t("col_user")}</th><th>${t("col_role")}</th><th>${t("col_contact")}</th>
        <th>${t("col_lang")}</th><th>${t("col_site2")}</th><th></th>
      </tr></thead><tbody>
      ${users.map((u) => `<tr>
        <td>${escapeHtml(u.name)}<br><span class="muted mono">${u.username}</span></td>
        <td>${t("role")[u.role] || u.role}</td>
        <td class="muted">${u.phone || ""}<br>${u.email || ""}</td>
        <td>${u.language}</td>
        <td class="muted">${escapeHtml(sites.find((s) => s.id === u.site_id)?.name || "—")}</td>
        <td>${isLocked(u) ? `<span class="muted">${t("locked_until")} ${fmtDateTime(u.locked_until)}</span>
          <button class="btn-secondary unlock-btn" data-user="${u.id}">${t("unlock")}</button>` : ""}
          <button class="btn-secondary reset-btn" data-user="${u.id}">${t("reset_pw")}</button></td>
      </tr>`).join("")}
      </tbody></table></div>
    </div>

    <div class="section">
      <h2>${t("outbox")}</h2>
      <p class="page-sub">${t("outbox_sub")}</p>
      <div class="table-scroll"><table class="table"><thead><tr>
        <th>${t("col_channel")}</th><th>${t("col_recipient")}</th>
        <th>${t("col_message")}</th><th>${t("col_status")}</th><th>${t("col_when")}</th>
      </tr></thead><tbody>
      ${outbox.map((n) => `<tr>
        <td><span class="state-pill ${n.channel === "dashboard" ? "resolved" : "acknowledged"}">${n.channel}</span></td>
        <td class="mono">${escapeHtml(n.recipient)}</td>
        <td>${escapeHtml(n.message)}</td>
        <td class="muted">${n.status}</td>
        <td class="muted">${fmtDateTime(n.sent_at)}</td>
      </tr>`).join("")}
      </tbody></table></div>
    </div>

    <div class="section">
      <h2>${t("audit")}</h2>
      <p class="page-sub">${t("audit_sub")}</p>
      <div class="filter-row">
        <button class="btn-secondary" id="audit-csv">${t("audit_csv")}</button>
        <select id="audit-filter">
          <option value="">${t("all_actions")}</option>
          ${[...new Set(audit.map((a) => a.action))].map((a) => `<option>${a}</option>`).join("")}
        </select>
      </div>
      <div class="table-scroll"><table class="table"><tbody id="audit-body"></tbody></table></div>
    </div>`;

  document.getElementById("audit-csv").addEventListener("click", () =>
    download(`${API}/admin/audit.csv?days=90`, "vertibottle_audit.csv"));
  document.getElementById("wh-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/admin/webhooks", { method: "POST", body: JSON.stringify({ url: new FormData(e.target).get("url") }) });
      prompt(t("wh_shown"), res.secret);
      renderAdmin(view);
    } catch (err) { alert(err.message); }
  });
  view.querySelectorAll(".wh-del").forEach((b) => b.addEventListener("click", async () => {
    await api(`/admin/webhooks/${b.dataset.id}`, { method: "DELETE" });
    renderAdmin(view);
  }));

  document.getElementById("crop-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const base = crops.find((c) => c.crop_name === f.get("base"));
    const { id, organisation_id, crop_name, ...bands } = base;
    try {
      await api("/crops", { method: "POST", body: JSON.stringify({ ...bands, crop_name: f.get("crop_name").trim().toLowerCase() }) });
      renderAdmin(view);
    } catch (err) { document.getElementById("crop-msg").textContent = err.message; }
  });

  view.querySelectorAll(".crop-del").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm(t("crop_delete_confirm"))) return;
    try { await api(`/crops/${b.dataset.crop}`, { method: "DELETE" }); renderAdmin(view); }
    catch (err) { alert(err.message); }
  }));

  view.querySelectorAll(".key-btn").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm(t("key_confirm"))) return;
    const res = await api(`/sites/${b.dataset.site}/nodes/${b.dataset.node}/key`, { method: "POST" });
    prompt(t("key_shown"), res.device_key);
  }));

  view.querySelectorAll(".site-toggle").forEach((b) => b.addEventListener("click", async () => {
    const active = b.dataset.active === "true";
    if (active && !confirm(t("deactivate_confirm"))) return;
    await api(`/sites/${b.dataset.site}/${active ? "deactivate" : "reactivate"}`, { method: "POST" });
    renderAdmin(view);
  }));

  view.querySelectorAll(".reset-btn").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm(t("reset_confirm"))) return;
    const res = await api(`/admin/users/${b.dataset.user}/reset-password`, { method: "POST" });
    prompt(t("reset_shown"), res.temporary_password);
  }));

  view.querySelectorAll(".unlock-btn").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    await api(`/admin/users/${b.dataset.user}/unlock`, { method: "POST" });
    renderAdmin(view);
  }));

  // register site
  document.getElementById("site-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const msg = document.getElementById("site-form-msg");
    try {
      await api("/sites", { method: "POST", body: JSON.stringify(Object.fromEntries(f)) });
      msg.innerHTML = `<p class="notice">✓</p>`;
      renderAdmin(view);
    } catch (err) {
      msg.innerHTML = `<p class="notice error">${escapeHtml(err.message)}</p>`;
    }
  });

  // thresholds editor
  const thFields = document.getElementById("th-fields");
  const thSite = document.getElementById("th-site");
  const TH_PARAMS = ["ph", "ec", "water_temp", "air_temp", "humidity", "water_level", "light"];
  /** Load the chosen site's bands into the threshold form. */
  async function loadThresholds() {
    const detail = await api(`/sites/${thSite.value}`);
    const b = detail.thresholds;
    const custom = new Set(b.overridden);
    // One labelled row per parameter: min, max, and — when this site differs
    // from its crop's default — a badge and a reset button.
    thFields.innerHTML = TH_PARAMS.map((p) => `
      <div class="th-row">
        <label for="th-${p}-min">${t("param")[p] || p}</label>
        <input id="th-${p}-min" name="${p}_min" type="number" step="any" value="${b[`${p}_min`]}"
          aria-label="${t("param")[p] || p} min">
        <input name="${p}_max" type="number" step="any" value="${b[`${p}_max`]}"
          aria-label="${t("param")[p] || p} max">
        <div class="th-status">${custom.has(p)
          ? `<span class="state-pill acknowledged">${t("th_custom")}</span>
             <button type="button" class="btn-secondary th-reset" data-param="${p}">${t("th_reset")}</button>`
          : `<span class="muted">${t("th_crop_default")} (${escapeHtml(b.crop_name)})</span>`}</div>
      </div>`).join("");
    thFields.querySelectorAll(".th-reset").forEach((btn) => btn.addEventListener("click", async () => {
      await api(`/sites/${thSite.value}/thresholds/${btn.dataset.param}`, { method: "DELETE" });
      loadThresholds();
    }));
  }
  thSite.addEventListener("change", loadThresholds);
  await loadThresholds();

  document.getElementById("th-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = {};
    new FormData(e.target).forEach((v, k) => { if (v !== "") body[k] = parseFloat(v); });
    const msg = document.getElementById("th-msg");
    try {
      await api(`/sites/${thSite.value}/thresholds`, { method: "PATCH", body: JSON.stringify(body) });
      msg.innerHTML = `<p class="notice">✓</p>`;
      loadThresholds();
    } catch (err) {
      msg.innerHTML = `<p class="notice error">${escapeHtml(err.message)}</p>`;
    }
  });

  // audit table w/ filter
  const auditBody = document.getElementById("audit-body");
  /** Draw the audit table, optionally for one action only. */
  function drawAudit(filter) {
    const rows = audit.filter((a) => !filter || a.action === filter);
    auditBody.innerHTML = rows.map((a) => `<tr>
      <td class="muted mono">${fmtDateTime(a.ts)}</td>
      <td class="mono">${escapeHtml(a.actor)}</td>
      <td><span class="state-pill closed">${a.action}</span></td>
      <td class="muted">${escapeHtml(a.detail)}</td>
    </tr>`).join("");
  }
  document.getElementById("audit-filter").addEventListener("change", (e) => drawAudit(e.target.value));
  drawAudit("");
}

/* ---------------- boot ---------------- */

// Kiosk/demo helpers: ?auto=<username> signs in with the demo password and
// ?lang=en|fr forces the UI language. Handy for projector setups and
// headless screenshots; harmless otherwise.
const bootParams = new URLSearchParams(location.search);
const forcedLang = bootParams.get("lang");
if (forcedLang === "en" || forcedLang === "fr") {
  lang = forcedLang;
  localStorage.setItem("vb_lang", lang);
  localStorage.setItem("vb_lang_manual", "1");  // an explicit choice, like the toggle
}
const autoUser = bootParams.get("auto");
if (autoUser) {
  api("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username: autoUser, password: "demo1234" }),
  }).then((data) => {
    token = data.token; me = data.user;
    localStorage.setItem("vb_token", token);
    localStorage.setItem("vb_me", JSON.stringify(me));
    showApp();
  }).catch(showLogin);
} else if (token && me) showApp(); else showLogin();

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
}
