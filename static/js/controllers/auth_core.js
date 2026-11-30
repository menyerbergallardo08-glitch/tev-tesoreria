// Modulo TEV: TEVAuthCore
window.TEVAuthCore = {
        async initApp() {
          // Clear any legacy localStorage token to prevent auto-login as directivo
          localStorage.removeItem('tev_token');
          const token = this.getToken();
          if (token) {
            try {
              const res = await fetch('/api/auth/me', {
                headers: { 'Authorization': 'Bearer ' + token }
              });
              if (res.ok) {
                this.currentUser = await res.json();
                await this.loadInitialData();
                this.restoreSaleDraft();
                await this.autoSyncBcvRate();
                this.startLiveSync();
              } else {
                sessionStorage.removeItem('tev_token');
              }
            } catch (e) {
              console.error(e);
            }
          }
        },

        async handleLogin() {
          this.loading = true;
          this.loginError = '';
          try {
            const res = await fetch('/api/auth/login', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(this.loginForm)
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al iniciar sesión');

            sessionStorage.setItem('tev_token', data.access_token);
            this.currentUser = data.user;
            await this.loadInitialData();
            this.startLiveSync();
            this.showToast('success', 'Bienvenido(a)', 'Ha ingresado como ' + this.currentUser.full_name);
          } catch (err) {
            this.loginError = err.message;
          } finally {
            this.loading = false;
          }
        },

        logout() {
          localStorage.removeItem('tev_token');
          sessionStorage.removeItem('tev_token');
          this.currentUser = null;
          this.activeTab = 'registro';
          this.loginForm = { username: '', password: '' };
        },

        async loadInitialData() {
          await this.loadAccounts();
          await this.loadAllAccounts();
          await this.loadCategories();
          await this.loadTransactions();
          if (this.currentUser?.role === 'administradora' || this.currentUser?.role === 'directivo') {
            await this.loadCashFlowAll();
          }
          await this.loadBcvRate();
          await this.loadSuppliers();
          if (this.currentUser?.role === 'directivo') {
            await this.loadUsers();
            await this.loadDirectorKpis();
          }
        },

        filterAccountStatus: 'active',
        async loadAccounts() {
          const token = this.getToken();
          const includeAll = (this.filterAccountStatus === 'all' || this.filterAccountStatus === 'inactive');
          const res = await fetch('/api/accounts' + (includeAll ? '?all=true' : ''), {
            headers: { 'Authorization': 'Bearer ' + token }
          });
          if (res.ok) {
            this.accounts = await res.json();
            if (this.accounts.length > 0) {
              const available = typeof this.getAvailableAccountsForForm === 'function' 
                ? this.getAvailableAccountsForForm() 
                : this.accounts.filter(a => a.is_active);
              const targetList = (available && available.length > 0) ? available : this.accounts;
              if (!this.form.account_id || !targetList.some(a => a.id === this.form.account_id)) {
                const firstActive = targetList.find(a => a.is_active) || targetList[0];
                this.form.account_id = firstActive.id;
              }
              if (typeof this.onAccountChange === 'function') {
                this.onAccountChange();
              }
            }
          }
        },

        async loadCategories() {
          const token = this.getToken();
          let url = '/api/categories?month=' + this.filterMonth;
          // Si estamos en la pestaña de presupuesto o filtrando todas/inactivas, incluimos las inactivas
          if (this.filterCategoryStatus === 'all' || this.filterCategoryStatus === 'inactive') {
            url += '&include_inactive=true';
          }
          const res = await fetch(url, {
            headers: { 'Authorization': 'Bearer ' + token }
          });
          if (res.ok) {
            let data = await res.json();
            if (this.filterCategoryStatus === 'active') {
              this.categories = data.filter(c => c.is_active);
            } else if (this.filterCategoryStatus === 'inactive') {
              this.categories = data.filter(c => !c.is_active);
            } else {
              this.categories = data;
            }
          }
        },

        _buildMovementsPeriodQuery() {
          const today = new Date().toISOString().split('T')[0];
          const curMonth = today.slice(0, 7);
          const mode = this.movFilterMode || 'mes';
          if (mode === 'dia') {
            const d = this.filterDate || today;
            return 'date=' + encodeURIComponent(d);
          }
          if (mode === 'rango') {
            const parts = [];
            if (this.movDateFrom) parts.push('date_from=' + encodeURIComponent(this.movDateFrom));
            if (this.movDateTo) parts.push('date_to=' + encodeURIComponent(this.movDateTo));
            return parts.length > 0 ? parts.join('&') : ('month=' + encodeURIComponent(this.movFilterMonth || this.filterMonth || curMonth));
          }
          const m = this.movFilterMonth || this.filterMonth || curMonth;
          return 'month=' + encodeURIComponent(m);
        },

        setMovFilterMode(mode) {
          this.movFilterMode = mode;
          const today = new Date().toISOString().split('T')[0];
          if (mode === 'dia' && !this.filterDate) {
            this.filterDate = today;
          } else if (mode === 'mes' && !this.movFilterMonth) {
            this.movFilterMonth = today.slice(0, 7);
          } else if (mode === 'rango') {
            if (!this.movDateFrom) {
              this.movDateFrom = today.slice(0, 7) + '-01';
            }
            if (!this.movDateTo) {
              this.movDateTo = today;
            }
          }
          this.loadTransactions();
        },

        async loadOutflowsSummary() {
          const token = this.getToken();
          if (!token) return;
          const periodQ = this._buildMovementsPeriodQuery();
          try {
            const res = await fetch('/api/transactions/outflows-summary?' + periodQ, {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.outflowsSummary = await res.json();
            }
          } catch (err) {
            console.error('Error cargando resumen de egresos:', err);
          }
        },

        getVisibleTransactionsTotalUsd() {
          return Math.round(
            (this.transactions || [])
              .filter(t => t.status !== 'ANULADO')
              .reduce((sum, t) => sum + (parseFloat(t.amount_usd) || 0), 0) * 100
          ) / 100;
        },

        toggleMovCategoryFilter(catId) {
          const idNum = parseInt(catId);
          const idx = (this.movSelectedCategoryIds || []).indexOf(idNum);
          if (idx >= 0) {
            this.movSelectedCategoryIds.splice(idx, 1);
          } else {
            this.movSelectedCategoryIds.push(idNum);
          }
          this.loadTransactions();
        },

        toggleMovSupplierFilter(name) {
          const clean = (name || '').trim();
          if (!clean) return;
          const idx = (this.movSelectedSuppliers || []).indexOf(clean);
          if (idx >= 0) {
            this.movSelectedSuppliers.splice(idx, 1);
          } else {
            this.movSelectedSuppliers.push(clean);
          }
          this.loadTransactions();
        },

        clearMovAdvancedFilters() {
          this.movSelectedCategoryIds = [];
          this.movSelectedSuppliers = [];
          this.movFilterSubtype = '';
          this.movShowCatDropdown = false;
          this.movShowSupDropdown = false;
          this.loadTransactions();
        },

        getAvailableSupplierFilterOptions() {
          const set = new Set();
          (this.suppliers || []).forEach(s => { if (s && s.name) set.add(s.name.trim()); });
          (this.transactions || []).forEach(t => {
            if (t && t.beneficiary && t.beneficiary.trim()) set.add(t.beneficiary.trim());
          });
          const q = (this.movSupplierFilterSearch || '').trim().toLowerCase();
          return Array.from(set)
            .sort((a, b) => a.localeCompare(b))
            .filter(n => !q || n.toLowerCase().includes(q));
        },

        getCategoryNameById(catId) {
          const c = (this.categories || []).find(x => x.id == catId);
          return c ? `${c.code} - ${c.name}` : `Partida #${catId}`;
        },

        async openBudgetCategoryDetail(cat) {
          this.budgetDetailCategory = cat;
          this.budgetDetailItems = [];
          this.isLoadingBudgetDetail = true;
          try {
            const token = this.getToken();
            const m = this.filterMonth || new Date().toISOString().slice(0, 7);
            const url = `/api/transactions?month=${encodeURIComponent(m)}&movement_type=EGRESO&subtype=GASTO_OPERATIVO&category_id=${cat.id}&limit=500`;
            const res = await fetch(url, { headers: { 'Authorization': 'Bearer ' + token } });
            if (res.ok) {
              const data = await res.json();
              this.budgetDetailItems = (data.items || []).filter(t => t.status !== 'ANULADO');
            }
          } catch (err) {
            console.error('Error cargando detalle de partida:', err);
          } finally {
            this.isLoadingBudgetDetail = false;
          }
        },

        printExpensesReport(customTitle = null, customItems = null, customSubtitle = null) {
          const items = (customItems || this.transactions || []).filter(t => t.status !== 'ANULADO');
          const totalUsd = items.reduce((s, t) => s + (parseFloat(t.amount_usd) || 0), 0);
          const gastosUsd = items.filter(t => t.subtype === 'GASTO_OPERATIVO').reduce((s, t) => s + (parseFloat(t.amount_usd) || 0), 0);
          const provUsd = items.filter(t => t.subtype === 'PAGO_PROVEEDOR').reduce((s, t) => s + (parseFloat(t.amount_usd) || 0), 0);
          const title = customTitle || 'Reporte Detallado de Pagos, Gastos y Egresos';
          const period = customSubtitle || this.outflowsSummary?.period_label || this.movFilterMonth || '';

          const filtersDesc = [];
          if (this.movFilterSubtype) filtersDesc.push('Tipo: ' + this.movFilterSubtype.replace(/_/g, ' '));
          if (!customItems && this.movSelectedCategoryIds.length > 0) {
            filtersDesc.push('Partidas: ' + this.movSelectedCategoryIds.map(id => this.getCategoryNameById(id)).join(', '));
          }
          if (!customItems && this.movSelectedSuppliers.length > 0) {
            filtersDesc.push('Proveedores: ' + this.movSelectedSuppliers.join(', '));
          }

          const esc = (v) => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
          const rowsHtml = items.map(t => `
            <tr>
              <td>${esc(this.formatDate(t.date))}</td>
              <td>${esc((t.subtype || t.movement_type || '').replace(/_/g, ' '))}</td>
              <td>${esc(t.category_name ? (t.category_code + ' - ' + t.category_name) : '-')}</td>
              <td><strong>${esc(t.beneficiary || '-')}</strong></td>
              <td>${esc(t.account_name || '-')}</td>
              <td style="font-family:monospace">${esc(t.reference_number || t.doc_number || '-')}</td>
              <td>${esc(t.description || '')}</td>
              <td style="text-align:right;white-space:nowrap">${t.currency === 'USD' ? '$' : (t.currency === 'USDT' ? 'USDT ' : 'Bs. ')}${this.formatNumber(t.amount_original)}</td>
              <td style="text-align:right;font-weight:bold;white-space:nowrap">$${this.formatNumber(t.amount_usd)}</td>
            </tr>
          `).join('');

          const win = window.open('', '_blank', 'width=1100,height=750');
          if (!win) {
            this.showToast('warning', 'Ventana Bloqueada', 'Permita las ventanas emergentes en su navegador para imprimir.');
            return;
          }
          win.document.write(`<!DOCTYPE html><html lang="es"><head><meta charset="UTF-8"><title>${esc(title)}</title>
            <style>
              body { font-family: Arial, sans-serif; color: #111827; padding: 20px; font-size: 11px; }
              .hdr { display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid #286a5f; padding-bottom: 10px; margin-bottom: 14px; }
              .hdr h1 { margin: 0; font-size: 17px; color: #286a5f; }
              .hdr p { margin: 2px 0; color: #4b5563; font-size: 11px; }
              .kpis { display: flex; gap: 12px; margin-bottom: 14px; }
              .kpi { flex: 1; border: 1px solid #d1d5db; border-radius: 8px; padding: 8px 12px; background: #f9fafb; }
              .kpi .lbl { font-size: 10px; text-transform: uppercase; color: #6b7280; font-weight: bold; }
              .kpi .val { font-size: 16px; font-weight: 900; margin-top: 2px; }
              .filters { background: #eff6ff; border: 1px solid #bfdbfe; padding: 6px 10px; border-radius: 6px; margin-bottom: 12px; font-size: 11px; }
              table { width: 100%; border-collapse: collapse; margin-top: 6px; }
              th, td { border: 1px solid #e5e7eb; padding: 6px 7px; text-align: left; vertical-align: top; }
              th { background: #f3f4f6; font-weight: bold; font-size: 10px; text-transform: uppercase; }
              tfoot td { background: #111827; color: #fff; font-weight: bold; font-size: 12px; }
              @media print { .no-print { display: none; } body { padding: 0; } }
            </style></head><body>
            <div class="hdr">
              <div>
                <h1>TODO ELÉCTRICO VALENCIA, C.A.</h1>
                <p>RIF: ${esc(this.companyRif || 'J-50248654-2')} | ${esc(title)}</p>
                <p><strong>Período:</strong> ${esc(period)}</p>
              </div>
              <div style="text-align:right">
                <p><strong>Emitido:</strong> ${new Date().toLocaleString('es-VE')}</p>
                <p><strong>Usuario:</strong> ${esc(this.currentUser?.full_name || '')}</p>
                <button class="no-print" onclick="window.print()" style="margin-top:6px;padding:6px 12px;background:#286a5f;color:#fff;border:none;border-radius:6px;cursor:pointer;font-weight:bold;">🖨️ Imprimir / Guardar PDF</button>
              </div>
            </div>
            ${filtersDesc.length > 0 ? `<div class="filters"><strong>Filtros aplicados:</strong> ${esc(filtersDesc.join('  |  '))}</div>` : ''}
            <div class="kpis">
              <div class="kpi"><div class="lbl">Gastos Operativos</div><div class="val" style="color:#be123c">$${this.formatNumber(gastosUsd)}</div></div>
              <div class="kpi"><div class="lbl">Pagos a Proveedores</div><div class="val" style="color:#c2410c">$${this.formatNumber(provUsd)}</div></div>
              <div class="kpi"><div class="lbl">Total en Reporte (${items.length} mov.)</div><div class="val" style="color:#065f46">$${this.formatNumber(totalUsd)}</div></div>
            </div>
            <table>
              <thead><tr><th>Fecha</th><th>Tipo</th><th>Partida</th><th>Beneficiario / Proveedor</th><th>Cuenta</th><th>Ref.</th><th>Descripción</th><th style="text-align:right">Original</th><th style="text-align:right">USD</th></tr></thead>
              <tbody>${rowsHtml || '<tr><td colspan="9" style="text-align:center;color:#6b7280">Sin movimientos</td></tr>'}</tbody>
              <tfoot><tr><td colspan="8" style="text-align:right">TOTAL GENERAL ($ USD):</td><td style="text-align:right">$${this.formatNumber(totalUsd)}</td></tr></tfoot>
            </table>
            <script>setTimeout(() => window.print(), 300);<\/script>
          </body></html>`);
          win.document.close();
        },

        printBudgetReport() {
          const cats = this.categories || [];
          const m = this.filterMonth || new Date().toISOString().slice(0, 7);
          const esc = (v) => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
          const rowsHtml = cats.map(c => `
            <tr>
              <td>${c.code}</td>
              <td><strong>${esc(c.name)}</strong></td>
              <td style="text-align:right">$${this.formatNumber(c.monthly_budget_usd)}</td>
              <td style="text-align:right;font-weight:bold;color:${c.status === 'ALERTA' ? '#be123c' : '#111827'}">$${this.formatNumber(c.spent_usd)}</td>
              <td style="text-align:right;color:${c.remaining_usd < 0 ? '#be123c' : '#047857'}">$${this.formatNumber(c.remaining_usd)}</td>
              <td style="text-align:center">${c.percentage_spent}%</td>
              <td style="text-align:center"><strong>${esc(c.status)}</strong></td>
            </tr>
          `).join('');
          const win = window.open('', '_blank', 'width=980,height=700');
          if (!win) return;
          win.document.write(`<!DOCTYPE html><html lang="es"><head><meta charset="UTF-8"><title>Control Presupuestario ${esc(m)}</title>
            <style>
              body { font-family: Arial, sans-serif; color: #111827; padding: 20px; font-size: 12px; }
              .hdr { display: flex; justify-content: space-between; border-bottom: 2px solid #286a5f; padding-bottom: 10px; margin-bottom: 14px; }
              .hdr h1 { margin: 0; font-size: 17px; color: #286a5f; }
              table { width: 100%; border-collapse: collapse; }
              th, td { border: 1px solid #e5e7eb; padding: 7px; }
              th { background: #f3f4f6; font-size: 11px; text-transform: uppercase; }
              tfoot td { background: #111827; color: #fff; font-weight: bold; }
              @media print { .no-print { display: none; } body { padding: 0; } }
            </style></head><body>
            <div class="hdr">
              <div><h1>TODO ELÉCTRICO VALENCIA, C.A.</h1><div>Control Presupuestario Mensual por Partida — Mes: <strong>${esc(m)}</strong></div></div>
              <div style="text-align:right"><div>Emitido: ${new Date().toLocaleString('es-VE')}</div><button class="no-print" onclick="window.print()" style="margin-top:6px;padding:6px 12px;background:#286a5f;color:#fff;border:none;border-radius:6px;cursor:pointer;font-weight:bold;">🖨️ Imprimir / PDF</button></div>
            </div>
            <table>
              <thead><tr><th>ID</th><th>Partida Presupuestaria</th><th style="text-align:right">Presupuesto ($)</th><th style="text-align:right">Gastado ($)</th><th style="text-align:right">Restante ($)</th><th style="text-align:center">%</th><th style="text-align:center">Estatus</th></tr></thead>
              <tbody>${rowsHtml}</tbody>
              <tfoot><tr><td colspan="2">TOTAL GENERAL</td><td style="text-align:right">$${this.formatNumber(this.calculateTotalBudget())}</td><td style="text-align:right">$${this.formatNumber(this.calculateTotalSpent())}</td><td style="text-align:right">$${this.formatNumber(this.calculateTotalRemaining())}</td><td style="text-align:center">${this.calculateTotalPercentage()}%</td><td></td></tr></tfoot>
            </table>
            <script>setTimeout(() => window.print(), 300);<\/script>
          </body></html>`);
          win.document.close();
        },

        async loadTransactions() {
          const token = this.getToken();
          if (!token) return;
          let url = '/api/transactions?' + this._buildMovementsPeriodQuery() + '&limit=1000';
          if (this.movFilterSubtype) {
            url += '&movement_type=EGRESO&subtype=' + encodeURIComponent(this.movFilterSubtype);
          } else if (this.filterType) {
            url += '&movement_type=' + encodeURIComponent(this.filterType);
          }
          if (this.movSelectedCategoryIds && this.movSelectedCategoryIds.length > 0) {
            url += '&category_ids=' + encodeURIComponent(this.movSelectedCategoryIds.join(','));
          }
          if (this.movSelectedSuppliers && this.movSelectedSuppliers.length > 0) {
            url += '&beneficiaries=' + encodeURIComponent(this.movSelectedSuppliers.join('||'));
          }

          const [txRes] = await Promise.all([
            fetch(url, { headers: { 'Authorization': 'Bearer ' + token } }),
            this.loadOutflowsSummary()
          ]);
          if (txRes && txRes.ok) {
            const data = await txRes.json();
            this.transactions = data.items || [];
          }
        },

        async loadCashFlowAll() {
          await this.loadCashFlow();
          await this.loadAnnualCashFlow();
          await this.loadDailyCashFlow();
          if (this.currentUser?.role === 'directivo') {
            await this.loadDirectorKpis();
          }
        },

        async loadCashFlow() {
          const token = this.getToken();
          const res = await fetch('/api/dashboard/cash-flow?month=' + this.filterMonth, {
            headers: { 'Authorization': 'Bearer ' + token }
          });
          if (res.ok) {
            this.cashFlowData = await res.json();
          }
        },

        async loadAnnualCashFlow() {
          const token = this.getToken();
          const res = await fetch('/api/dashboard/cash-flow-annual?year=2026', {
            headers: { 'Authorization': 'Bearer ' + token }
          });
          if (res.ok) {
            this.annualCashFlow = await res.json();
          }
        },

        async loadDailyCashFlow() {
          const token = this.getToken();
          const res = await fetch('/api/dashboard/cash-flow-daily?month=' + this.filterMonth, {
            headers: { 'Authorization': 'Bearer ' + token }
          });
          if (res.ok) {
            const data = await res.json();
            this.dailyCashFlow = data.days;
            this.dailyCashFlowTotals = data.totals || {};
          }
        },

        async loadUsers() {
          const token = this.getToken();
          const res = await fetch('/api/auth/users', {
            headers: { 'Authorization': 'Bearer ' + token }
          });
          if (res.ok) {
            this.usersList = await res.json();
          }
        },

        openTransferModal() {
          this.transferForm.amount_origin = '';
          this.transferForm.amount_destination = '';
          this.transferForm.reference_number = '';
          this.transferForm.description = '';
          this.showTransferModal = true;
        },

        onTransferAccountsChange() {
          this.recalcTransfer('origin');
        },

        getAccountCurrency(accId) {
          const a = this.accounts.find(x => x.id === accId);
          return a ? a.currency : '';
        },

        // CALCULADORA BIDIRECCIONAL DE TRASPASOS (IMAGEN 1)
        recalcTransfer(source) {
          const origCurr = this.getAccountCurrency(this.transferForm.origin_account_id);
          const destCurr = this.getAccountCurrency(this.transferForm.destination_account_id);
          const rate = parseFloat(this.transferForm.exchange_rate) || 1.0;

          if (origCurr === destCurr) {
            if (source === 'origin') {
              this.transferForm.amount_destination = this.transferForm.amount_origin;
            } else if (source === 'dest') {
              this.transferForm.amount_origin = this.transferForm.amount_destination;
            }
            return;
          }

          // Si sale VES y entra USD/USDT
          if (origCurr === 'VES' && (destCurr === 'USD' || destCurr === 'USDT')) {
            if (source === 'origin' || source === 'rate') {
              const orig = parseFloat(this.transferForm.amount_origin) || 0;
              this.transferForm.amount_destination = rate > 0 ? (orig / rate).toFixed(2) : 0;
            } else if (source === 'dest') {
              const dest = parseFloat(this.transferForm.amount_destination) || 0;
              this.transferForm.amount_origin = (dest * rate).toFixed(2);
            }
          }
          // Si sale USD/USDT y entra VES
          else if ((origCurr === 'USD' || origCurr === 'USDT') && destCurr === 'VES') {
            if (source === 'origin' || source === 'rate') {
              const orig = parseFloat(this.transferForm.amount_origin) || 0;
              this.transferForm.amount_destination = (orig * rate).toFixed(2);
            } else if (source === 'dest') {
              const dest = parseFloat(this.transferForm.amount_destination) || 0;
              this.transferForm.amount_origin = rate > 0 ? (dest / rate).toFixed(2) : 0;
            }
          }
        },

        openOnePageReport() {
          this.showOnePageModal = true;
        },

        printReport() {
          window.print();
        },

        sumAnnual(prop) {
          if (!this.annualCashFlow?.months) return 0;
          return this.annualCashFlow.months.reduce((acc, m) => acc + (m[prop] || 0), 0);
        },

        async openInitialBalancesModal() {
          const token = this.getToken();
          const res = await fetch('/api/accounts/monthly-balances?month=' + this.filterMonth, {
            headers: { 'Authorization': 'Bearer ' + token }
          });
          if (res.ok) {
            const data = await res.json();
            this.monthlyBalancesForm = data.balances;
            this.showInitialBalancesModal = true;
          }
        },

        async saveInitialBalances() {
          const token = this.getToken();
          try {
            const payload = {
              month: this.filterMonth,
              balances: this.monthlyBalancesForm.map(b => ({
                account_id: b.account_id,
                initial_balance: parseFloat(b.initial_balance) || 0.0
              }))
            };
            const res = await fetch('/api/accounts/monthly-balances', {
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify(payload)
            });
            if (res.ok) {
              this.showInitialBalancesModal = false;
              this.showToast('success', 'Saldos Actualizados', 'Los saldos iniciales fueron guardados.');
              await this.loadCashFlowAll();
              await this.loadAccounts();
            }
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        async changeOwnPassword() {
          const token = this.getToken();
          try {
            const res = await fetch('/api/auth/change-password', {
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify(this.changePasswordForm)
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al cambiar contraseña');

            this.showChangePasswordModal = false;
            this.changePasswordForm = { old_password: '', new_password: '' };
            this.showToast('success', 'Éxito', 'Su contraseña ha sido cambiada.');
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        async createUser() {
          const token = this.getToken();
          try {
            const res = await fetch('/api/auth/users', {
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify(this.newUserForm)
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al crear usuario');

            this.showNewUserModal = false;
            this.newUserForm = { full_name: '', username: '', role: 'cajera', password: '' };
            this.showToast('success', 'Usuario Creado', 'El nuevo usuario fue registrado con éxito.');
            await this.loadUsers();
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        openResetPasswordModal(user) {
          this.selectedUserForReset = user;
          this.resetPasswordForm.new_password = '';
          this.showResetPasswordModal = true;
        },

        async resetUserPassword() {
          const token = this.getToken();
          try {
            const res = await fetch('/api/auth/users/' + this.selectedUserForReset.id + '/password', {
              method: 'PATCH',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify(this.resetPasswordForm)
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al restablecer');

            this.showResetPasswordModal = false;
            this.showToast('success', 'Clave Restablecida', 'La clave fue actualizada.');
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        async toggleUserStatus(userId) {
          const token = this.getToken();
          try {
            const res = await fetch('/api/auth/users/' + userId + '/toggle-status', {
              method: 'PATCH',
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.showToast('success', 'Estado Actualizado', 'El estado del usuario fue modificado.');
              await this.loadUsers();
            }
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        openEditUserModal(user) {
          this.editUserForm = {
            id: user.id,
            full_name: user.full_name,
            username: user.username,
            role: user.role,
            password: ''
          };
          this.showEditUserModal = true;
        },

        async saveEditUser() {
          const token = this.getToken();
          try {
            const payload = {
              full_name: this.editUserForm.full_name,
              username: this.editUserForm.username,
              role: this.editUserForm.role
            };
            if (this.editUserForm.password && this.editUserForm.password.trim().length >= 4) {
              payload.password = this.editUserForm.password.trim();
            }

            const res = await fetch('/api/auth/users/' + this.editUserForm.id, {
              method: 'PUT',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify(payload)
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al actualizar usuario');

            this.showEditUserModal = false;
            this.showToast('success', 'Usuario Actualizado', 'Los datos del usuario se guardaron con éxito.');
            await this.loadUsers();
          } catch (err) {
            this.showToast('error', 'Error al editar', err.message);
          }
        },

        async deleteUser(user) {
          if (!confirm(`¿Está seguro de eliminar definitivamente al usuario "${user.username}" (${user.full_name})? Esta acción no se puede deshacer.`)) {
            return;
          }
          const token = this.getToken();
          try {
            const res = await fetch('/api/auth/users/' + user.id, {
              method: 'DELETE',
              headers: { 'Authorization': 'Bearer ' + token }
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al eliminar usuario');

            this.showToast('success', 'Usuario Eliminado', data.message || 'Usuario eliminado con éxito.');
            await this.loadUsers();
          } catch (err) {
            this.showToast('error', 'Error al eliminar', err.message);
          }
        },


        async purgeTestUsers() {
          if (!confirm('¿Desea eliminar TODOS los usuarios de prueba existentes y dejar únicamente la cuenta Master/Directivo?')) {
            return;
          }
          const token = this.getToken();
          try {
            const res = await fetch('/api/users/purge-test-users', {
              method: 'POST',
              headers: { 'Authorization': 'Bearer ' + token }
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al purgar usuarios');

            this.showToast('success', 'Limpieza Completa', data.message);
            await this.loadUsers();
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        async loadAuditLogs() {
          const token = this.getToken();
          try {
            let url = '/api/audit-logs?limit=150';
            if (this.auditFilterAction) url += '&action=' + encodeURIComponent(this.auditFilterAction);
            if (this.auditFilterUser) url += '&username=' + encodeURIComponent(this.auditFilterUser);
            const res = await fetch(url, {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.auditLogs = await res.json();
            }
          } catch (err) {
            console.error('Error al cargar pistas de auditoria:', err);
          }
          if (this.currentUser?.role === 'directivo') {
            await this.loadDirectorKpis();
          }
        },

        async loadDirectorKpis() {
          if (this.currentUser?.role !== 'directivo') return;
          this.loadingDirectorKpis = true;
          const token = this.getToken();
          try {
            const m = this.filterMonth || new Date().toISOString().slice(0, 7);
            const res = await fetch('/api/dashboard/director-kpis?month=' + m, {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.directorKpis = await res.json();
            }
          } catch (err) {
            console.error('Error al cargar KPIs de direccion:', err);
          } finally {
            this.loadingDirectorKpis = false;
          }
        },

        viewAuditDetail(log) {
          this.selectedAuditDetail = log;
          this.showAuditDetailModal = true;
        },

        formatJsonPayload(jsonStr) {
          if (!jsonStr) return '{}';
          try {
            const parsed = typeof jsonStr === 'string' ? JSON.parse(jsonStr) : jsonStr;
            return JSON.stringify(parsed, null, 2);
          } catch (e) {
            return String(jsonStr);
          }
        },

        getAvailableAccountsForForm() {
          if (!this.accounts || !Array.isArray(this.accounts)) return [];
          const seen = new Set();
          const uniqueAccounts = [];
          for (const a of this.accounts) {
            if (!a.is_active) continue;
            if (this.form && this.form.movement_type === 'EGRESO') {
              if (a.only_income || (a.name && a.name.toUpperCase().includes('CASHEA'))) {
                continue;
              }
            }
            const norm = (a.name || '').trim().toLowerCase();
            if (!seen.has(norm)) {
              seen.add(norm);
              uniqueAccounts.push(a);
            }
          }
          return uniqueAccounts;
        },

        getUniqueActiveAccounts() {
          if (!this.accounts || !Array.isArray(this.accounts)) return [];
          const seen = new Set();
          const unique = [];
          for (const a of this.accounts) {
            if (!a.is_active) continue;
            const norm = (a.name || '').trim().toLowerCase();
            if (!seen.has(norm)) {
              seen.add(norm);
              unique.push(a);
            }
          }
          return unique;
        },

        getAccountBalance(name) {
          if (!this.accounts || !Array.isArray(this.accounts)) return 0.0;
          const search = (name || '').trim().toLowerCase();
          const acc = this.accounts.find(a => 
            (a.name && a.name.toLowerCase() === search) ||
            (a.name && a.name.toLowerCase().includes(search))
          );
          return acc ? (acc.current_balance || 0.0) : 0.0;
        },

};
