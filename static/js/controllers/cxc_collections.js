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
            discount_usd: 0,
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

        applyAbonoDiffAsDiscount() {
          if (!this.selectedCreditObj) return;
          const pending = parseFloat(this.selectedCreditObj.pending_balance_usd || 0);
          const paid = this.abonoForm.is_mixed ? this.getAbonoMixedTotalUsd() : parseFloat(this.abonoForm.amount_original || 0);
          const diff = Math.round(Math.max(0, pending - paid) * 100) / 100;
          this.abonoForm.discount_usd = diff;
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
          const discountUsd = Math.round(Math.max(0, parseFloat(this.abonoForm.discount_usd || 0)) * 100) / 100;
          payload.discount_usd = discountUsd;
          let totalUsdToPay = parseFloat(this.abonoForm.amount_original || 0);
          const maxPayable = Math.max(0, (this.selectedCreditObj.pending_balance_usd || 0) - discountUsd);

          if (this.abonoForm.is_mixed && !this.abonoForm.is_retention) {
            totalUsdToPay = roundNumber(this.getAbonoMixedTotalUsd(), 2);
            if (totalUsdToPay <= 0) {
              this.showToast('error', 'Monto Inválido', 'Debe ingresar un monto válido en el pago mixto.');
              return;
            }
            if (totalUsdToPay > (maxPayable + 0.05)) {
              this.showToast('error', 'Monto Excedido', `El total mixto ($${totalUsdToPay}) supera el saldo neto tras descuento ($${maxPayable.toFixed(2)}).`);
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
            if (totalUsdToPay > (maxPayable + 0.05)) {
              this.showToast('error', 'Monto Excedido', `El monto ($${totalUsdToPay}) supera el saldo neto tras descuento ($${maxPayable.toFixed(2)}).`);
              return;
            }
            payload.amount_original = totalUsdToPay;
            payload.currency = 'USD';
          }

          const opType = this.abonoForm.is_retention ? 'Retención SENIAT de Cliente' : (this.abonoForm.is_mixed ? 'Cobro Mixto (Multipago)' : 'Pago / Cobro Líquido');
          const discLine = discountUsd > 0 ? `\n• Descuento Pago Divisas: -$${discountUsd.toFixed(2)}` : '';
          const confMsg = `¿Confirma registrar este abono de CxC?\n\n• Operación: ${opType}\n• Cliente: ${this.selectedCreditObj.client_name}\n• Documento: ${this.selectedCreditObj.doc_type} #${this.selectedCreditObj.doc_number}\n• Monto cobrado: $${totalUsdToPay}${discLine}` + (this.abonoForm.is_retention ? `\n• N° Comprobante SENIAT: ${this.abonoForm.tax_retention_proof}` : '');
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
          const validAccounts = (this.accounts || []).filter(a => a.is_active && a.account_type !== 'CXC' && a.account_type !== 'RETENCION_CLIENTE');
          const firstAcc = validAccounts.length > 0 ? validAccounts[0] : null;
          this.historicalDebtForm = {
            client_name: '',
            client_rif: '',
            doc_type: 'FACTURA_FISCAL',
            doc_number: '',
            emission_date: '',
            amount_usd: '',
            seller_code: '',
            notes: '',
            collect_now: true,
            collect_date: new Date().toISOString().split('T')[0],
            collect_account_id: firstAcc ? firstAcc.id : '',
            collect_amount_original: '',
            collect_currency: firstAcc ? firstAcc.currency : 'USD',
            collect_exchange_rate: this.bcvRate || '',
            collect_reference: ''
          };
          this.showHistoricalDebtModal = true;
        },

        onHistoricalAccountChange() {
          const accObj = (this.accounts || []).find(a => Number(a.id) === Number(this.historicalDebtForm.collect_account_id));
          if (accObj) {
            this.historicalDebtForm.collect_currency = accObj.currency;
            if (accObj.currency === 'VES' && !this.historicalDebtForm.collect_exchange_rate) {
              this.historicalDebtForm.collect_exchange_rate = this.bcvRate || '';
            }
          }
          this.onHistoricalCurrencyChange();
        },

        onHistoricalCurrencyChange() {
          const f = this.historicalDebtForm || {};
          const usdAmt = parseFloat(String(f.amount_usd || '').replace(',', '.')) || 0;
          if (usdAmt <= 0) return;
          if ((f.collect_currency || 'USD') === 'VES') {
            const rate = parseFloat(String(f.collect_exchange_rate || this.bcvRate || 0).replace(',', '.')) || 0;
            if (rate > 1) {
              this.historicalDebtForm.collect_amount_original = (usdAmt * rate).toFixed(2);
            }
          } else {
            this.historicalDebtForm.collect_amount_original = usdAmt.toFixed(2);
          }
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

          const payload = {
            client_name: f.client_name.trim(),
            client_rif: (f.client_rif || '').trim(),
            doc_type: f.doc_type || 'FACTURA_FISCAL',
            doc_number: f.doc_number.trim(),
            emission_date: f.emission_date,
            amount_usd: amt,
            seller_code: f.seller_code || null,
            notes: (f.notes || '').trim(),
            collect_now: !!f.collect_now
          };

          if (f.collect_now) {
            if (!f.collect_account_id) {
              this.showToast('error', 'Cuenta Requerida', 'Seleccione la cuenta o banco donde ingresa el cobro.');
              return;
            }
            const rawCollect = String(f.collect_amount_original || '').trim();
            const parsedCollect = rawCollect ? parseFloat(rawCollect.replace(',', '.')) : amt;
            if (isNaN(parsedCollect) || parsedCollect <= 0) {
              this.showToast('error', 'Monto de Cobro Inválido', 'Ingrese el monto que está pagando el cliente hoy.');
              return;
            }
            payload.collect_account_id = Number(f.collect_account_id);
            payload.collect_amount_original = parsedCollect;
            payload.collect_currency = f.collect_currency || 'USD';
            payload.collect_date = f.collect_date || new Date().toISOString().split('T')[0];
            payload.collect_exchange_rate = parseFloat(String(f.collect_exchange_rate || this.bcvRate || 0).replace(',', '.')) || null;
            payload.collect_reference = (f.collect_reference || '').trim();
          }

          try {
            const token = this.getToken();
            const res = await fetch('/api/cxc/historical-debt', {
              method: 'POST',
              headers: {
                'Authorization': 'Bearer ' + token,
                'Content-Type': 'application/json'
              },
              body: JSON.stringify(payload)
            });
            const data = await res.json();
            if (res.ok) {
              this.lastCreatedHistoricalId = data.id || null;
              this.cxcStatusFilter = (data.credit_status === 'PAGADO') ? 'TODOS' : '';
              this.cxcChannelFilter = 'TODOS';
              this.cxcSearch = '';
              this.showToast('success', f.collect_now ? 'CxC Anterior Cobrada' : 'CxC Anterior Registrada', data.message);
              this.showHistoricalDebtModal = false;
              await this.loadReceivables();
              if (f.collect_now) {
                await this.loadInitialData();
                if (typeof this.loadLiveMonitor === 'function') await this.loadLiveMonitor();
              }
            } else {
              this.showToast('error', 'Error al Registrar', data.detail || 'No se pudo registrar el saldo anterior.');
            }
          } catch (e) {
            this.showToast('error', 'Error', 'Error de conexión al registrar CxC anterior.');
          }
        },

        openConvertInvoiceModal(credit) {
          this.selectedConvertNoteObj = credit;
          const validAccounts = (this.accounts || []).filter(a => a.is_active && a.account_type !== 'CXC' && a.account_type !== 'RETENCION_CLIENTE');
          const firstAcc = validAccounts.length > 0 ? validAccounts[0] : null;
          this.convertInvoiceForm = {
            new_doc_number: '',
            invoice_date: new Date().toISOString().split('T')[0],
            new_total_usd: credit.original_amount_usd,
            notes: '',
            has_retention: false,
            retention_amount_original: '',
            retention_currency: 'VES',
            retention_exchange_rate: this.bcvRate || '',
            retention_proof: '',
            collect_now: false,
            collect_date: new Date().toISOString().split('T')[0],
            collect_account_id: firstAcc ? firstAcc.id : '',
            collect_amount_original: credit.pending_balance_usd,
            collect_currency: firstAcc ? firstAcc.currency : 'USD',
            collect_exchange_rate: this.bcvRate || '',
            collect_reference: ''
          };
          this.showConvertInvoiceModal = true;
        },

        onConvertAccountChange() {
          const accObj = (this.accounts || []).find(a => Number(a.id) === Number(this.convertInvoiceForm.collect_account_id));
          if (accObj) {
            this.convertInvoiceForm.collect_currency = accObj.currency;
            if (accObj.currency === 'VES' && !this.convertInvoiceForm.collect_exchange_rate) {
              this.convertInvoiceForm.collect_exchange_rate = this.bcvRate || '';
            }
          }
        },

        getConvertRetentionUsd() {
          const f = this.convertInvoiceForm || {};
          if (!f.has_retention) return 0;
          const raw = parseFloat(String(f.retention_amount_original || 0).replace(',', '.')) || 0;
          if (raw <= 0) return 0;
          if ((f.retention_currency || 'VES') === 'VES') {
            const rate = parseFloat(String(f.retention_exchange_rate || this.bcvRate || 1).replace(',', '.')) || 1;
            return Math.round((raw / rate) * 100) / 100;
          }
          return Math.round(raw * 100) / 100;
        },

        getConvertPendingPreviewUsd() {
          if (!this.selectedConvertNoteObj) return 0;
          const newTotal = parseFloat(String(this.convertInvoiceForm.new_total_usd || 0).replace(',', '.')) || 0;
          const paid = parseFloat(this.selectedConvertNoteObj.total_abonado_usd || 0);
          const retUsd = this.getConvertRetentionUsd();
          return Math.max(0, Math.round((newTotal - paid - retUsd) * 100) / 100);
        },

        async submitConvertToInvoice() {
          if (!this.selectedConvertNoteObj) return;
          const f = this.convertInvoiceForm || {};
          const docNum = (f.new_doc_number || '').trim();
          if (!docNum) {
            this.showToast('error', 'Factura Requerida', 'Ingrese el N° de la Factura Fiscal emitida.');
            return;
          }
          const newTotal = parseFloat(String(f.new_total_usd || '').replace(',', '.'));
          if (isNaN(newTotal) || newTotal <= 0) {
            this.showToast('error', 'Monto Inválido', 'Ingrese el monto total válido de la Factura Fiscal.');
            return;
          }
          const alreadyPaid = parseFloat(this.selectedConvertNoteObj.total_abonado_usd || 0);
          if (newTotal < alreadyPaid - 0.01) {
            this.showToast('error', 'Monto Menor a Abonado', `El total ($${newTotal.toFixed(2)}) no puede ser menor a lo ya abonado ($${alreadyPaid.toFixed(2)}).`);
            return;
          }

          const payload = {
            new_doc_number: docNum,
            invoice_date: f.invoice_date || new Date().toISOString().split('T')[0],
            new_total_usd: newTotal,
            notes: (f.notes || '').trim(),
            has_retention: !!f.has_retention,
            collect_now: !!f.collect_now
          };

          if (f.has_retention) {
            const rawRet = parseFloat(String(f.retention_amount_original || '').replace(',', '.'));
            if (isNaN(rawRet) || rawRet <= 0) {
              this.showToast('error', 'Retención Inválida', 'Ingrese el monto de la retención SENIAT.');
              return;
            }
            const proof = (f.retention_proof || '').trim();
            if (!proof) {
              this.showToast('error', 'Comprobante Requerido', 'Ingrese el N° de comprobante SENIAT (14 dígitos).');
              return;
            }
            payload.retention_amount_original = rawRet;
            payload.retention_currency = f.retention_currency || 'VES';
            payload.retention_exchange_rate = parseFloat(String(f.retention_exchange_rate || this.bcvRate || 0).replace(',', '.')) || null;
            payload.retention_proof = proof;
          }

          if (f.collect_now) {
            if (!f.collect_account_id) {
              this.showToast('error', 'Cuenta Requerida', 'Seleccione la cuenta o banco donde ingresa el cobro.');
              return;
            }
            const rawCollect = String(f.collect_amount_original || '').trim();
            const parsedCollect = rawCollect ? parseFloat(rawCollect.replace(',', '.')) : this.getConvertPendingPreviewUsd();
            if (isNaN(parsedCollect) || parsedCollect <= 0) {
              this.showToast('error', 'Monto de Cobro Inválido', 'Ingrese el monto que cobra hoy.');
              return;
            }
            payload.collect_account_id = Number(f.collect_account_id);
            payload.collect_amount_original = parsedCollect;
            payload.collect_currency = f.collect_currency || 'USD';
            payload.collect_date = f.collect_date || new Date().toISOString().split('T')[0];
            payload.collect_exchange_rate = parseFloat(String(f.collect_exchange_rate || this.bcvRate || 0).replace(',', '.')) || null;
            payload.collect_reference = (f.collect_reference || '').trim();
          }

          try {
            const token = this.getToken();
            const res = await fetch(`/api/receivables/${this.selectedConvertNoteObj.id}/convert-to-invoice`, {
              method: 'POST',
              headers: {
                'Authorization': 'Bearer ' + token,
                'Content-Type': 'application/json'
              },
              body: JSON.stringify(payload)
            });
            const data = await res.json();
            if (res.ok) {
              this.showToast('success', 'Convertida a Factura Fiscal', data.message);
              this.showConvertInvoiceModal = false;
              await this.loadReceivables();
              await this.loadInitialData();
              if (typeof this.loadLiveMonitor === 'function') await this.loadLiveMonitor();
            } else {
              this.showToast('error', 'Error al Facturar', data.detail || 'No se pudo convertir la Nota de Entrega.');
            }
          } catch (e) {
            this.showToast('error', 'Error', 'Error de conexión al convertir la Nota de Entrega.');
          }
        },

};
