// Modulo TEV: TEVCashClose
window.TEVCashClose = {
        isAccountPOS() {
          const acc = this.accounts.find(a => a.id === this.form.account_id);
          if (!acc) return false;
          const name = acc.name.toUpperCase();
          return name.includes('BANCO') || name.includes('PUNTO') || name.includes('POS') || name.includes('BANESCO') || name.includes('BANCARIBE') || name.includes('VENEZUELA');
        },

        async loadCashCloseSummary() {
          try {
            const token = this.getToken();
            const res = await fetch(`/api/cash-close/summary?date=${this.cuadreDate}`, {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.cashCloseSummary = await res.json();
              if (this.cashCloseSummary.existing_close) {
                this.cuadreNotes = this.cashCloseSummary.existing_close.notes || '';
              }
            }
            await this.loadCashCloseHistory();
          } catch (e) {
            console.error('Error loading cash close summary:', e);
          }
        },

        async setCuadreDate(type) {
          const d = new Date();
          if (type === 'yesterday') {
            d.setDate(d.getDate() - 1);
          }
          const yyyy = d.getFullYear();
          const mm = String(d.getMonth() + 1).padStart(2, '0');
          const dd = String(d.getDate()).padStart(2, '0');
          this.cuadreDate = `${yyyy}-${mm}-${dd}`;
          await this.loadCashCloseSummary();
          if (typeof this.loadLiveMonitor === 'function') {
            await this.loadLiveMonitor();
          }
        },

        async loadCashCloseHistory() {
          try {
            const token = this.getToken();
            const res = await fetch('/api/cash-close/history', {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.cashCloseHistory = await res.json();
            }
          } catch (e) {
            console.error('Error loading cash close history:', e);
          }
        },

        calculatePhysicalUsdDiff() {
          if (!this.cashCloseSummary) return 0;
          const expected = this.cashCloseSummary.collections_summary?.cash_usd_net || 0;
          return roundNumber(this.calculatePhysicalUsd() - expected, 2);
        },

        calculatePhysicalVesDiff() {
          if (!this.cashCloseSummary) return 0;
          const expected = this.cashCloseSummary.collections_summary?.cash_ves_net || 0;
          return roundNumber(this.calculatePhysicalVes() - expected, 2);
        },

        calculateCuadreDifference() {
          if (!this.cashCloseSummary) return 0;
          const diffUSD = this.calculatePhysicalUsdDiff();
          const diffVES = this.calculatePhysicalVesDiff();
          const bcv = this.cashCloseSummary.collections_summary?.bcv_rate || this.cashCloseSummary?.bcv_rate || this.bcvRate || 881.0;
          const diff = roundNumber(diffUSD + (diffVES / bcv), 2);
          return Math.abs(diff) < 0.01 ? 0 : diff;
        },

        filteredCuadreTransactions() {
          if (!this.cashCloseSummary || !this.cashCloseSummary.transactions_audit) return [];
          let list = this.cashCloseSummary.transactions_audit;
          if (this.cuadreAuditFilter && this.cuadreAuditFilter !== 'ALL') {
            list = list.filter(t => t.channel_type === this.cuadreAuditFilter);
          }
          if (this.cuadreAuditSearch && this.cuadreAuditSearch.trim()) {
            const q = this.cuadreAuditSearch.trim().toLowerCase();
            list = list.filter(t => 
              (t.doc_number && String(t.doc_number).toLowerCase().includes(q)) ||
              (t.client_name && String(t.client_name).toLowerCase().includes(q)) ||
              (t.reference_number && String(t.reference_number).toLowerCase().includes(q)) ||
              (t.pos_lot_number && String(t.pos_lot_number).toLowerCase().includes(q)) ||
              (t.channel && String(t.channel).toLowerCase().includes(q)) ||
              (t.seller_name && String(t.seller_name).toLowerCase().includes(q))
            );
          }
          return list;
        },

        filteredCuadreTotalUsd() {
          return roundNumber(this.filteredCuadreTransactions().reduce((acc, t) => acc + (t.amount_usd || 0), 0), 2);
        },

        filteredCuadreTotalVes() {
          return roundNumber(this.filteredCuadreTransactions().reduce((acc, t) => acc + (t.amount_ves || 0), 0), 2);
        },

        setCommissionsFilterMode(mode) {
          this.commissionsFilterMode = mode;
          const today = new Date().toISOString().split('T')[0];
          if (mode === 'dia' && !this.commissionsDate) {
            this.commissionsDate = today;
          } else if (mode === 'semana' && (!this.commissionsWeekStart || !this.commissionsWeekEnd)) {
            this.setCommissionsCurrentWeek();
            return;
          } else if (mode === 'rango') {
            if (!this.commissionsDateFrom) this.commissionsDateFrom = today.slice(0, 7) + '-01';
            if (!this.commissionsDateTo) this.commissionsDateTo = today;
          } else if (mode === 'mes' && !this.commissionsMonth) {
            this.commissionsMonth = today.slice(0, 7);
          }
          this.loadCommissions();
        },

        setCommissionsCurrentWeek() {
          const now = new Date();
          const day = now.getDay();
          const diff = now.getDate() - day + (day === 0 ? -6 : 1);
          const mon = new Date(now.getFullYear(), now.getMonth(), diff);
          const sun = new Date(now.getFullYear(), now.getMonth(), diff + 6);
          const fmt = (dt) => {
            const y = dt.getFullYear();
            const m = String(dt.getMonth() + 1).padStart(2, '0');
            const d = String(dt.getDate()).padStart(2, '0');
            return `${y}-${m}-${d}`;
          };
          this.commissionsWeekStart = fmt(mon);
          this.commissionsWeekEnd = fmt(sun);
          this.commissionsFilterMode = 'semana';
          this.loadCommissions();
        },

        shiftCommissionsWeek(deltaWeeks) {
          const base = this.commissionsWeekStart ? new Date(this.commissionsWeekStart + 'T12:00:00') : new Date();
          base.setDate(base.getDate() + (deltaWeeks * 7));
          const day = base.getDay();
          const diff = base.getDate() - day + (day === 0 ? -6 : 1);
          const mon = new Date(base.getFullYear(), base.getMonth(), diff);
          const sun = new Date(base.getFullYear(), base.getMonth(), diff + 6);
          const fmt = (dt) => {
            const y = dt.getFullYear();
            const m = String(dt.getMonth() + 1).padStart(2, '0');
            const d = String(dt.getDate()).padStart(2, '0');
            return `${y}-${m}-${d}`;
          };
          this.commissionsWeekStart = fmt(mon);
          this.commissionsWeekEnd = fmt(sun);
          this.loadCommissions();
        },

        selectCommissionsWeekFromDate(dateStr) {
          if (!dateStr) return;
          const d = new Date(dateStr + 'T12:00:00');
          const day = d.getDay();
          const diff = d.getDate() - day + (day === 0 ? -6 : 1);
          const mon = new Date(d.getFullYear(), d.getMonth(), diff);
          const sun = new Date(d.getFullYear(), d.getMonth(), diff + 6);
          const fmt = (dt) => {
            const y = dt.getFullYear();
            const m = String(dt.getMonth() + 1).padStart(2, '0');
            const dd = String(dt.getDate()).padStart(2, '0');
            return `${y}-${m}-${dd}`;
          };
          this.commissionsWeekStart = fmt(mon);
          this.commissionsWeekEnd = fmt(sun);
          this.loadCommissions();
        },

        async loadCommissions() {
          try {
            this.isLoadingCommissions = true;
            const token = this.getToken();
            const mode = this.commissionsFilterMode || 'semana';
            let url = '/api/commissions?';
            if (mode === 'dia') {
              const d = this.commissionsDate || new Date().toISOString().split('T')[0];
              url += `start_date=${encodeURIComponent(d)}&end_date=${encodeURIComponent(d)}`;
            } else if (mode === 'semana') {
              url += `start_date=${encodeURIComponent(this.commissionsWeekStart)}&end_date=${encodeURIComponent(this.commissionsWeekEnd)}`;
            } else if (mode === 'rango') {
              url += `start_date=${encodeURIComponent(this.commissionsDateFrom)}&end_date=${encodeURIComponent(this.commissionsDateTo)}`;
            } else {
              url += `month=${encodeURIComponent(this.commissionsMonth)}`;
            }
            const res = await fetch(url, {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.commissionsData = await res.json();
            }
          } catch (e) {
            console.error('Error loading commissions:', e);
          } finally {
            this.isLoadingCommissions = false;
          }
        },

        async executeSaveDailyCashClose() {
          if (!this.cashCloseSummary) return;
          try {
            const token = this.getToken();
            const diff = this.calculateCuadreDifference();
            const physicalUSD = this.calculatePhysicalUsd();
            const physicalVES = this.calculatePhysicalVes();
            const payload = {
              date: this.cuadreDate,
              cajero_name: this.currentUser?.full_name || 'Cajero',
              verified_by: 'Administración',
              status: Math.abs(diff) < 0.01 ? 'CUADRADO' : (diff > 0 ? 'SOBRANTE' : 'FALTANTE'),
              profit_sales_total_usd: this.cashCloseSummary.sales_summary?.net_sales_usd || 0,
              sales_fiscal_iva_usd: this.cashCloseSummary.sales_summary?.fiscal_iva_usd || 0,
              sales_notes_credit_usd: this.cashCloseSummary.sales_summary?.notes_credit_usd || 0,
              sales_notes_collected_usd: this.cashCloseSummary.sales_summary?.notes_collected_usd || 0,
              returns_total_usd: this.cashCloseSummary.sales_summary?.returns_total_usd || 0,
              net_sales_usd: this.cashCloseSummary.sales_summary?.net_sales_usd || 0,
              cash_usd_physical: physicalUSD > 0 ? physicalUSD : (this.cashCloseSummary.collections_summary?.cash_usd_net || 0),
              cash_ves_physical: physicalVES > 0 ? physicalVES : (this.cashCloseSummary.collections_summary?.cash_ves_net || 0),
              pos_total_usd: this.cashCloseSummary.collections_summary?.pos_total_usd || 0,
              bank_transfers_usd: this.cashCloseSummary.collections_summary?.bank_transfers_usd || 0,
              zelle_usd: this.cashCloseSummary.collections_summary?.zelle_usd || 0,
              binance_usd: this.cashCloseSummary.collections_summary?.binance_usd || 0,
              cashea_usd: this.cashCloseSummary.collections_summary?.cashea_usd || 0,
              retentions_iva_usd: this.cashCloseSummary.collections_summary?.retentions_iva_usd || 0,
              retentions_islr_usd: this.cashCloseSummary.collections_summary?.retentions_islr_usd || 0,
              expenses_caja_usd: this.cashCloseSummary.collections_summary?.expenses_caja_usd || 0,
              total_collected_real_usd: this.cashCloseSummary.collections_summary?.total_collected_real_usd || 0,
              total_expected_usd: this.cashCloseSummary.sales_summary?.net_sales_usd || 0,
              difference_usd: diff,
              notes: this.cuadreNotes
            };

            const res = await fetch('/api/cash-close', {
              method: 'POST',
              headers: {
                'Authorization': 'Bearer ' + token,
                'Content-Type': 'application/json'
              },
              body: JSON.stringify(payload)
            });

            if (res.ok) {
              const d = await res.json();
              this.showToast('success', 'Cuadre Guardado', d.message);
              await this.loadCashCloseSummary();
            } else {
              const err = await res.json();
              this.showToast('error', 'Error', err.detail || 'No se pudo guardar el cuadre');
            }
          } catch (e) {
            this.showToast('error', 'Error', 'Error de conexión');
          }
        },

        openCashCloseReceipt() {
          this.showCashCloseReceiptModal = true;
        },

        async loadSalesAccumulated() {
          try {
            const token = this.getToken();
            let url = `/api/sales/accumulated?filter_mode=${this.salesFilterMode}`;
            if (this.salesFilterMode === 'dia') {
              url += `&date=${this.salesFilterDate}`;
            } else {
              url += `&month=${this.filterMonth}`;
            }
            const res = await fetch(url, {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.salesAccumulatedData = await res.json();
            }
          } catch (e) {
            console.error('Error loading accumulated sales:', e);
          }
        },

        
        liveSyncInterval: null,

        
        saveSaleDraft() {
          try {
            localStorage.setItem('tev_draft_sale', JSON.stringify(this.liveSaleForm));
          } catch (e) {}
        },

        restoreSaleDraft() {
          try {
            const raw = localStorage.getItem('tev_draft_sale');
            if (raw) {
              const d = JSON.parse(raw);
              if (d && (d.doc_number || d.client_name || d.amount_original)) {
                const todayDate = this.liveSaleForm.date;
                this.liveSaleForm = Object.assign(this.liveSaleForm, d, { date: todayDate });
                this.showToast('info', 'Borrador Recuperado', 'Se restauraron los datos que estabas ingresando.');
              }
            }
          } catch (e) {}
        },

        clearSaleDraft() {
          try {
            localStorage.removeItem('tev_draft_sale');
          } catch (e) {}
        },


        calculatePhysicalVes() {
          return (
            (this.arqueoVES.b500 || 0) * 500 +
            (this.arqueoVES.b200 || 0) * 200 +
            (this.arqueoVES.b100 || 0) * 100 +
            (this.arqueoVES.b50 || 0) * 50 +
            (this.arqueoVES.b20 || 0) * 20 +
            (this.arqueoVES.b10 || 0) * 10
          );
        },

        calculateVesEquivalent() {
          const amt = parseFloat(this.form.amount_original) || 0;
          const rate = parseFloat(this.form.exchange_rate || this.bcvRate) || 827.74;
          return this.formatNumber(amt * rate);
        },

        checkDuplicateReference() {
          if (!this.form.reference_number || this.form.reference_number.trim().length < 3 || this.form.subtype === 'VENTA_DIARIA') {
            this.duplicateWarning = false;
            this.duplicateWarningMessage = '';
            return;
          }
          const ref = this.form.reference_number.trim().toLowerCase();
          const match = this.transactions.find(t => t.reference_number && t.reference_number.trim().toLowerCase() === ref && t.status !== 'ANULADO');
          if (match) {
            this.duplicateWarning = true;
            this.duplicateWarningMessage = 'La referencia "' + match.reference_number + '" ya fue registrada el ' + match.date + ' por $' + this.formatNumber(match.amount_usd) + ' (' + (match.beneficiary || match.subtype) + '). ¡Verifique antes de pagar!';
          } else {
            this.duplicateWarning = false;
            this.duplicateWarningMessage = '';
          }
        },

        calculatePhysicalUsd() {
          return (this.arqueo.b100 * 100) +
                 (this.arqueo.b50 * 50) +
                 (this.arqueo.b20 * 20) +
                 (this.arqueo.b10 * 10) +
                 (this.arqueo.b5 * 5) +
                 (this.arqueo.b1 * 1);
        },

        resetArqueo() {
          if (this.arqueoCurrency === 'USD') {
            this.arqueo = { b100: 0, b50: 0, b20: 0, b10: 0, b5: 0, b1: 0 };
          } else {
            this.arqueoVES = { b500: 0, b200: 0, b100: 0, b50: 0, b20: 0, b10: 0 };
          }
        },

        

        openArqueoReceiptModal() {
          this.showArqueoReceiptModal = true;
        },

        executePrintReceipt() {
          window.print();
        },

        async openOnePageReport() {
          this.showOnePageModal = true;
          this.onePageMode = 'mensual';
          if (!this.onePageDate) {
            this.onePageDate = new Date().toISOString().split('T')[0];
          }
          await this.loadDailyOnePage();
        },

        async loadDailyOnePage() {
          try {
            const token = this.getToken();
            const res = await fetch('/api/dashboard/daily-closing?date=' + this.onePageDate, {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.dailyOnePageData = await res.json();
            }
          } catch(e) { console.error(e); }
        },

        printArqueo() {
          this.showArqueoReceiptModal = true;
        },

        printArqueoVES() {
          window.print();
        },

        printCashCloseReceipt() {
          window.print();
        },

};
