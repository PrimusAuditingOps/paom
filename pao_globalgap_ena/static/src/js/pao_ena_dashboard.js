/** @odoo-module **/
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onWillStart } from "@odoo/owl";

class EnaDashboard extends Component {
    static template = "pao_globalgap_ena.EnaDashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.user = useService("user");
        this.state = useState({
            loading: true,
            anio: new Date().getFullYear(),
            anios: [],
            esAdmin: false,
            // Meta del año seleccionado (0 = sin meta configurada)
            meta: 0,
            // Contadores generales
            total: 0,
            realizadas: 0,
            programadas: 0,
            no_realizadas: 0,
            candidatos: 0,
            en_proceso: 0,
            // Alertas
            vencidas: 0,
            proximas: 0,
            // Por coordinadora
            por_coordinadora: [],
            // Por mes
            por_mes: Array(12).fill(0),
        });
        onWillStart(async () => {
            this.state.esAdmin = await this.user.hasGroup("pao_globalgap_ena.group_ena_admin");
            await this._cargarAnios();
            await this._cargarDatos();
        });
    }

    // ── Años disponibles: los que tienen auditorías o meta, más el actual ──
    async _cargarAnios() {
        const anios = new Set([new Date().getFullYear()]);
        const grupos = await this.orm.readGroup("ena.solicitud", [], ["anio"], ["anio"]);
        for (const g of grupos) {
            if (g.anio) anios.add(g.anio);
        }
        const metas = await this.orm.searchRead("ena.kpi", [], ["anio"]);
        for (const m of metas) {
            if (m.anio) anios.add(m.anio);
        }
        this.state.anios = [...anios].sort((a, b) => b - a);
    }

    async onChangeAnio(ev) {
        this.state.anio = parseInt(ev.target.value, 10);
        await this._cargarDatos();
    }

    async _cargarDatos() {
        this.state.loading = true;
        const anio = this.state.anio;

        // ── Meta del año ──────────────────────────────────────────────────
        const kpi = await this.orm.searchRead("ena.kpi", [["anio", "=", anio]], ["meta"], { limit: 1 });
        this.state.meta = kpi.length ? kpi[0].meta : 0;

        // ── Totales por etapa ──────────────────────────────────────────────
        const grupos = await this.orm.readGroup(
            "ena.solicitud",
            [["anio", "=", anio]],
            ["stage"],
            ["stage"]
        );
        let total = 0;
        const conteo = {};
        for (const g of grupos) {
            conteo[g.stage] = g.stage_count;
            total += g.stage_count;
        }
        this.state.total       = total;
        this.state.realizadas  = conteo["realizada"]   || 0;
        this.state.programadas = conteo["programada"]  || 0;
        this.state.no_realizadas = conteo["no_realizada"] || 0;
        this.state.candidatos  = conteo["candidato"]   || 0;
        this.state.en_proceso  = (conteo["asignada"] || 0)
                               + (conteo["notificada"]    || 0);

        // ── Alertas de ventana ────────────────────────────────────────────
        const alertas = await this.orm.readGroup(
            "ena.solicitud",
            [["anio", "=", anio], ["stage", "not in", ["realizada", "no_realizada"]]],
            ["alerta_ventana"],
            ["alerta_ventana"]
        );
        this.state.vencidas = 0;
        this.state.proximas = 0;
        for (const a of alertas) {
            if (a.alerta_ventana === "vencido")  this.state.vencidas  = a.alerta_ventana_count;
            if (a.alerta_ventana === "proximo")  this.state.proximas  = a.alerta_ventana_count;
        }

        // ── Por coordinadora ──────────────────────────────────────────────
        const porCoord = await this.orm.readGroup(
            "ena.solicitud",
            [["anio", "=", anio], ["coordinadora_id", "!=", false]],
            ["coordinadora_id", "stage"],
            ["coordinadora_id", "stage"],
            { lazy: false }
        );
        const coordMap = {};
        for (const r of porCoord) {
            const id   = r.coordinadora_id[0];
            const name = r.coordinadora_id[1];
            if (!coordMap[id]) {
                coordMap[id] = { id, name, realizadas: 0, en_proceso: 0, total: 0 };
            }
            coordMap[id].total += r.__count;
            if (r.stage === "realizada") coordMap[id].realizadas += r.__count;
            else coordMap[id].en_proceso += r.__count;
        }
        this.state.por_coordinadora = Object.values(coordMap)
            .sort((a, b) => b.total - a.total);

        // ── Por mes (ENAs realizadas) ─────────────────────────────────────
        const porMes = await this.orm.readGroup(
            "ena.solicitud",
            [
                ["anio", "=", anio],
                ["stage", "=", "realizada"],
                ["month", "!=", false]
            ],
            ["month"],
            ["month"]
        );
        const meses = Array(12).fill(0);
        for (const r of porMes) {
            meses[r.month - 1] += r.month_count;
        }
        this.state.por_mes = meses;
        this.state.loading = false;
    }

    get porcentajeMeta() {
        if (!this.state.meta) return 0;
        return Math.min(100, Math.round((this.state.realizadas / this.state.meta) * 100));
    }

    get colorMeta() {
        const p = this.porcentajeMeta;
        if (p >= 80) return "#1e8449";
        if (p >= 50) return "#d4ac0d";
        return "#cb4335";
    }

    get maxBarMes() {
        return Math.max(...this.state.por_mes, 1);
    }

    onClickConfigurarMeta() {
        this.action.doAction("pao_globalgap_ena.action_ena_kpi");
    }

    // ── Navegación rápida ─────────────────────────────────────────────────
    _irALista(domain_extra) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Auditorías No Anunciadas",
            res_model: "ena.solicitud",
            view_mode: "list,form",
            views: [[false, "list"], [false, "form"]],
            domain: [["anio", "=", this.state.anio], ...domain_extra],
        });
    }

    onClickRealizadas()   { this._irALista([["stage", "=", "realizada"]]); }
    onClickProgramadas()  { this._irALista([["stage", "=", "programada"]]); }
    onClickVencidas()     { this._irALista([["alerta_ventana", "=", "vencido"]]); }
    onClickProximas()     { this._irALista([["alerta_ventana", "=", "proximo"]]); }
    onClickCandidatos()   { this._irALista([["stage", "=", "candidato"]]); }
    onClickEnProceso()    { this._irALista([["stage", "in", ["asignada", "notificada"]]]); }
    onClickNoRealizadas() { this._irALista([["stage", "=", "no_realizada"]]); }

    onClickCoordinadora(coord) {
        this._irALista([["coordinadora_id", "=", coord.id]]);
    }
}

registry.category("actions").add("ena_dashboard", EnaDashboard);
