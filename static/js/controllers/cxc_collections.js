// Modulo TEV: TEVCxcCollections
window.TEVCxcCollections = {
        computeCxcKpis(list) {
          const kpis = {
            total_pending_usd: 0,
            total_clientes_pending_usd: 0,
            total_cashea_pending_usd: 0
          };
          (list || []).forEach(item => {
            const pend = parseFloat(item.pending_balance_usd || 0);
            if (pend > 0.01) {
              kpis.total_pending_usd += pend;
              if (item.is_cashea) {
                kpis.total_cashea_pending_usd += pend;
              } else {
                kpis.total_clientes_pending_usd += pend;
              }
            }
          });
          kpis.total_pending_usd = Math.round(kpis.total_pending_usd * 100) / 100;
          kpis.total_clientes_pending_usd = Math.round(kpis.total_clientes_pending_usd * 100) / 100;
          kpis.total_cashea_pending_usd = Math.round(kpis.total_cashea_pending_usd * 100) / 100;
          this.cxcKpis = kpis;
        },

        getFilteredReceivables() {
          const list = Array.isArray(this.receivablesList) ? this.receivablesList : [];
          const ch = this.cxcChannelFilter || 'TODOS';
          const filtered = list.filter(item => {
            if (ch === 'CASHEA') return !!item.is_cashea;
            if (ch === 'CLIENTES') return !item.is_cashea;
            return true;
          });
          if (this.lastCreatedHistoricalId) {
            const idx = filtered.findIndex(item => item.id === this.lastCreatedHistoricalId);
            if (idx > 0) {
              const copy = [...filtered];
              const [target] = copy.splice(idx, 1);
              copy.unshift(target);
              return copy;
            }
          }
          return filtered;
        },

        async loadReceivables() {
          try {
            const token = this.getToken();
            const params = new URLSearchParams();
            if (this.cxcStatusFilter) params.append('status_filter', this.cxcStatusFilter);
            if (this.cxcSearch) params.append('search', this.cxcSearch);

            const res = await fetch(`/api/receivables?${params.toString()}`, {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.receivablesList = await res.json();
              if (!this.cxcSearch && (!this.cxcStatusFilter || this.cxcStatusFilter === 'TODOS')) {
                this.computeCxcKpis(this.receivablesList);
              } else {
                const kpiRes = await fetch('/api/receivables', {
                  headers: { 'Authorization': 'Bearer ' + token }
                });
                if (kpiRes.ok) {
                  this.computeCxcKpis(await kpiRes.json());
                }
              }
            }
          } catch (e) {
            console.error('Error loading receivables:', e);
          }
        },

        openAbonoModal(credit) {
          this.selectedCreditObj = credit;
          const validAccounts = (this.accounts || []).filter(a => a.is_active && a.account_type !== 'CXC' && a.account_type !== 'RETENCION_CLIENTE');
          const firstAcc = validAccounts.length > 0 ? validAccounts[0] : null;
          this.abonoForm = {
            date: new Date().toISOString().split('T')[0],
            amount_original: credit.pending_balance_usd,
            currency: 'USD',
            account_id: firstAcc ? firstAcc.id : 1,
            reference_number: '',
            description: `Abono a ${credit.doc_type} #${credit.doc_number}`,
            is_retention: false,
            tax_retention_proof: '',
            is_mixed: false,
            payments: [
              {
                account_id: firstAcc ? firstAcc.id : 1,
                amount_original: credit.pending_balance_usd,
                currency: firstAcc ? firstAcc.currency : 'USD',
                reference_number: ''
              }
            ]
          };
          this.showAbonoModal = true;
        },

        toggleAbonoMixed() {
          this.abonoForm.is_mixed = !this.abonoForm.is_mixed;
        },

        addAbonoPaymentLine() {
          const validAccounts = (this.accounts || []).filter(a => a.is_active && a.account_type !== 'CXC' && a.account_type !== 'RETENCION_CLIENTE');
          const firstAcc = validAccounts.length > 0 ? validAccounts[0] : null;
          this.abonoForm.payments.push({
            account_id: firstAcc ? firstAcc.id : 1,
            amount_original: 0,
            currency: firstAcc ? firstAcc.currency : 'USD',
            reference_number: ''
          });
        },

        removeAbonoPaymentLine(idx) {
          if (this.abonoForm.payments.length > 1) {
            this.abonoForm.payments.splice(idx, 1);
          }
        },

        onAbonoAccountChange(p) {
          const accObj = (this.accounts || []).find(a => a.id === p.account_id);
          if (accObj) {
            p.currency = accObj.currency;
          }
        },

        getAbonoMixedTotalUsd() {
          if (!this.abonoForm || !this.abonoForm.payments) return 0;
          const bcv = this.bcvRate || 881.0;
          return this.abonoForm.payments.reduce((acc, p) => {
            const accObj = (this.accounts || []).find(a => a.id === p.account_id);
            const curr = accObj ? accObj.currency : (p.currency || 'USD');
            const amt = parseFloat(p.amount_original || 0);
            if (curr === 'VES') {
              return acc + (amt / bcv);
            }
            return acc + amt;
          }, 0);
        },

        async submitAbono() {
          if (!this.selectedCreditObj) return;

          if (this.abonoForm.is_retention && (!this.abonoForm.tax_retention_proof || !this.abonoForm.tax_retention_proof.trim())) {
            this.showToast('error', 'Comprobante Requerido', 'Debe indicar el N° de comprobante de retención SENIAT.');
            return;
          }

          let payload = { ...this.abonoForm };
          let totalUsdToPay = parseFloat(this.abonoForm.amount_original || 0);

          if (this.abonoForm.is_mixed && !this.abonoForm.is_retention) {
            totalUsdToPay = roundNumber(this.getAbonoMixedTotalUsd(), 2);
            if (totalUsdToPay <= 0) {
              this.showToast('error', 'Monto Inválido', 'Debe ingresar un monto válido en el pago mixto.');
              return;
            }
            if (totalUsdToPay > (this.selectedCreditObj.pending_balance_usd + 0.05)) {
              this.showToast('error', 'Monto Excedido', `El total mixto ($${totalUsdToPay}) no puede superar el saldo pendiente ($${this.selectedCreditObj.pending_balance_usd}).`);
              return;
            }
            payload.is_mixed = true;
            payload.payments = this.abonoForm.payments;
          } else {
            // Pago Simple o Retención SENIAT: eliminar payments para que el backend use exactamente amount_original
            delete payload.payments;
            payload.is_mixed = false;
            if (isNaN(totalUsdToPay) || totalUsdToPay <= 0) {
              this.showToast('error', 'Monto Inválido', 'Debe ingresar un monto mayor a cero.');
              return;
            }
            if (totalUsdToPay > (this.selectedCreditObj.pending_balance_usd + 0.05)) {
              this.showToast('error', 'Monto Excedido', `El monto ($${totalUsdToPay}) no puede superar el saldo pendiente ($${this.selectedCreditObj.pending_balance_usd}).`);
              return;
            }
            payload.amount_original = totalUsdToPay;
            payload.currency = 'USD';
          }

          const opType = this.abonoForm.is_retention ? 'Retención SENIAT de Cliente' : (this.abonoForm.is_mixed ? 'Cobro Mixto (Multipago)' : 'Pago / Cobro Líquido');
          const confMsg = `¿Confirma registrar este abono de CxC?\n\n• Operación: ${opType}\n• Cliente: ${this.selectedCreditObj.client_name}\n• Documento: ${this.selectedCreditObj.doc_type} #${this.selectedCreditObj.doc_number}\n• Monto: $${totalUsdToPay}` + (this.abonoForm.is_retention ? `\n• N° Comprobante SENIAT: ${this.abonoForm.tax_retention_proof}` : '');
          if (!confirm(confMsg)) return;

          try {
            const token = this.getToken();
            const res = await fetch(`/api/receivables/${this.selectedCreditObj.id}/abono`, {
              method: 'POST',
              headers: {
                'Authorization': 'Bearer ' + token,
                'Content-Type': 'application/json'
              },
              body: JSON.stringify(payload)
            });

            if (res.ok) {
              const d = await res.json();
              this.showToast('success', 'Abono Registrado', d.message);
              this.showAbonoModal = false;
              await this.loadReceivables();
              await this.loadInitialData();
            } else {
              const err = await res.json();
              this.showToast('error', 'Error', err.detail || 'No se pudo registrar el abono');
            }
          } catch (e) {
            this.showToast('error', 'Error', 'Error de conexión');
          }
        },

        openHistoricalDebtModal() {
          this.historicalDebtForm = {
            client_name: '',
            client_rif: '',
            doc_type: 'FACTURA_FISCAL',
            doc_number: '',
            emission_date: '',
            amount_usd: '',
            seller_code: '',
            notes: ''
          };
          this.showHistoricalDebtModal = true;
        },

        async submitHistoricalDebt() {
          const f = this.historicalDebtForm || {};
          const amt = parseFloat(String(f.amount_usd || '').replace(',', '.'));
          if (!f.client_name || !f.client_name.trim()) {
            this.showToast('error', 'Cliente Requerido', 'Ingrese el nombre o razón social del cliente.');
            return;
          }
          if (!f.doc_number || !f.doc_number.trim()) {
            this.showToast('error', 'Documento Requerido', 'Ingrese el número de factura o nota de entrega.');
            return;
          }
          if (!f.emission_date) {
            this.showToast('error', 'Fecha Requerida', 'Seleccione la fecha original de emisión del documento.');
            return;
          }
          if (isNaN(amt) || amt <= 0) {
            this.showToast('error', 'Monto Inválido', 'Ingrese un saldo pendiente en USD mayor a cero.');
            return;
          }
          try {
            const token = this.getToken();
            const res = await fetch('/api/cxc/historical-debt', {
              method: 'POST',
              headers: {
                'Authorization': 'Bearer ' + token,
                'Content-Type': 'application/json'
              },
              body: JSON.stringify({
                client_name: f.client_name.trim(),
                client_rif: (f.client_rif || '').trim(),
                doc_type: f.doc_type || 'FACTURA_FISCAL',
                doc_number: f.doc_number.trim(),
                emission_date: f.emission_date,
                amount_usd: amt,
                seller_code: f.seller_code || null,
                notes: (f.notes || '').trim()
              })
            });
            const data = await res.json();
            if (res.ok) {
              this.lastCreatedHistoricalId = data.id || null;
              this.cxcStatusFilter = '';
              this.cxcChannelFilter = 'TODOS';
              this.cxcSearch = '';
              this.showToast('success', 'CxC Anterior Registrada', `${data.doc_type} #${data.doc_number} por $${amt.toFixed(2)} agregada a Cuentas x Cobrar. Ya aparece arriba lista para cobrar/abonar.`);
              this.showHistoricalDebtModal = false;
              await this.loadReceivables();
            } else {
              this.showToast('error', 'Error al Registrar', data.detail || 'No se pudo registrar el saldo anterior.');
            }
          } catch (e) {
            this.showToast('error', 'Error', 'Error de conexión al registrar CxC anterior.');
          }
        },

};
