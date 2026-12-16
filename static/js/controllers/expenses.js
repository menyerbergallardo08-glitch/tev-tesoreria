// Modulo TEV: TEVExpenses
window.TEVExpenses = {
        toggleRetentionAssistant() {
          if (!this.retentionAssistant) {
            this.retentionAssistant = {
              active: false,
              total_invoice: '',
              tax_base: '',
              calc_iva: 0,
              iva_rate: 0.75,
              islr_rate: 0.0,
              ret_iva_amt: 0,
              ret_islr_amt: 0,
              total_retention: 0,
              net_to_pay: 0,
              proof_number: ''
            };
          }
          this.retentionAssistant.active = !this.retentionAssistant.active;
          if (this.retentionAssistant.active) {
            this.recalculateRetentions();
          } else {
            this.form.tax_retention_amount = 0;
            this.form.tax_retention_proof = '';
          }
        },

        recalculateRetentions(source = 'total') {
          if (!this.retentionAssistant || !this.retentionAssistant.active) return;
          
          let totalInv = parseFloat(String(this.retentionAssistant.total_invoice || '0').replace(',', '.')) || 0;
          let base = parseFloat(String(this.retentionAssistant.tax_base || '0').replace(',', '.')) || 0;
          
          if (source === 'total' && totalInv > 0) {
            // Deducción automática: Base = Total / 1.16
            base = Math.round((totalInv / 1.16) * 100) / 100;
            this.retentionAssistant.tax_base = base;
          } else if (source === 'base' && base > 0) {
            // Deducción automática: Total = Base * 1.16
            const calcIva = Math.round((base * 0.16) * 100) / 100;
            totalInv = Math.round((base + calcIva) * 100) / 100;
            this.retentionAssistant.total_invoice = totalInv;
          }
          
          // El IVA no puede ser mayor al 16% de la base ni exceder la diferencia
          const iva = Math.max(0, Math.round((totalInv - base) * 100) / 100);
          this.retentionAssistant.calc_iva = iva;
          
          // Retención IVA: Solo sobre el IVA facturado
          const retIva = Math.round((iva * (this.retentionAssistant.iva_rate || 0)) * 100) / 100;
          // Retención ISLR: Solo sobre la base imponible
          const retIslr = Math.round((base * (this.retentionAssistant.islr_rate || 0)) * 100) / 100;
          const totalRet = Math.round((retIva + retIslr) * 100) / 100;
          const netToPay = Math.max(0, Math.round((totalInv - totalRet) * 100) / 100);
          
          this.retentionAssistant.ret_iva_amt = retIva;
          this.retentionAssistant.ret_islr_amt = retIslr;
          this.retentionAssistant.total_retention = totalRet;
          this.retentionAssistant.net_to_pay = netToPay;
          
          if (netToPay > 0) {
            const assistantCurr = this.retentionAssistant.currency || 'USD';
            if (assistantCurr === 'USD' && this.selectedAccountCurrency === 'VES') {
              this.form.amount_usd = netToPay;
              this.recalculateExpenseUsd('usd');
            } else {
              this.form.amount_original = netToPay;
              this.recalculateExpenseUsd('original');
            }
            if (this.isMultiPaymentExpense) {
              this.multiPaymentTotalUsd = this.selectedAccountCurrency === 'VES'
                ? this.parseAmount(this.form.amount_usd)
                : (assistantCurr === 'USD' ? netToPay : this.parseAmount(this.form.amount_usd));
            }
          }
        },

        toggleDiscountAssistant() {
          if (!this.discountAssistant) {
            this.discountAssistant = {
              active: false,
              currency: 'USD',
              total_invoice: '',
              apply_discount_after_nc: true,
              items: [
                { kind: 'PRONTO_PAGO', mode: 'percent', value: '', doc_ref: '', computed_amount: 0 }
              ],
              nc_total: 0,
              subtotal_after_nc: 0,
              discount_total: 0,
              discount_amount: 0,
              net_to_pay: 0
            };
          }
          if (!Array.isArray(this.discountAssistant.items) || this.discountAssistant.items.length === 0) {
            this.discountAssistant.items = [
              { kind: 'PRONTO_PAGO', mode: 'percent', value: '', doc_ref: '', computed_amount: 0 }
            ];
          }
          this.discountAssistant.active = !this.discountAssistant.active;
          if (this.discountAssistant.active) {
            this.recalculateDiscount();
          }
        },

        addDeductionItem(defaultKind = 'NOTA_CREDITO') {
          if (!this.discountAssistant) this.toggleDiscountAssistant();
          if (!Array.isArray(this.discountAssistant.items)) this.discountAssistant.items = [];
          const defaultMode = defaultKind === 'NOTA_CREDITO' ? 'amount' : 'percent';
          this.discountAssistant.items.push({
            kind: defaultKind,
            mode: defaultMode,
            value: '',
            doc_ref: '',
            computed_amount: 0
          });
          this.recalculateDiscount();
        },

        removeDeductionItem(idx) {
          if (!this.discountAssistant || !Array.isArray(this.discountAssistant.items)) return;
          if (this.discountAssistant.items.length > 1) {
            this.discountAssistant.items.splice(idx, 1);
            this.recalculateDiscount();
          }
        },

        buildDeductionsDescriptionSuffix() {
          const da = this.discountAssistant;
          if (!da || !da.active || !(da.discount_amount > 0)) return '';
          const parts = [];
          for (const it of (da.items || [])) {
            const amt = parseFloat(it.computed_amount) || 0;
            if (amt <= 0) continue;
            const ref = (it.doc_ref || '').trim();
            if (it.kind === 'NOTA_CREDITO') {
              parts.push(`NC${ref ? ' #' + ref : ''}: -${amt.toFixed(2)}`);
            } else if (it.kind === 'PRONTO_PAGO') {
              const tag = it.mode === 'percent' ? `-${it.value}%` : 'Fijo';
              parts.push(`Desc. Pronto Pago (${tag}): -${amt.toFixed(2)}`);
            } else {
              parts.push(`Ajuste${ref ? ' (' + ref + ')' : ''}: -${amt.toFixed(2)}`);
            }
          }
          if (parts.length === 0) return '';
          const curr = da.currency || 'USD';
          return ` [Deducciones Factura (${curr}): Total ${da.total_invoice} | ${parts.join(' | ')} | Neto Pagado: ${(da.net_to_pay || 0).toFixed(2)}]`;
        },

        recalculateDiscount() {
          if (!this.discountAssistant || !this.discountAssistant.active) return;
          const da = this.discountAssistant;
          if (!Array.isArray(da.items) || da.items.length === 0) {
            da.items = [{ kind: 'PRONTO_PAGO', mode: 'percent', value: '', doc_ref: '', computed_amount: 0 }];
          }
          const tot = this.parseAmount(da.total_invoice);
          let ncTotal = 0;
          let discTotal = 0;

          // 1. Primero calcular Notas de Crédito
          for (const it of da.items) {
            if (it.kind !== 'NOTA_CREDITO') continue;
            const val = this.parseAmount(it.value);
            let amt = 0;
            if (it.mode === 'percent') {
              amt = Math.round(tot * (val / 100) * 100) / 100;
            } else {
              amt = val;
            }
            amt = Math.max(0, Math.min(amt, Math.max(0, Math.round((tot - ncTotal) * 100) / 100)));
            it.computed_amount = Math.round(amt * 100) / 100;
            ncTotal = Math.round((ncTotal + it.computed_amount) * 100) / 100;
          }

          const subtotalAfterNc = Math.max(0, Math.round((tot - ncTotal) * 100) / 100);
          const discountBase = (da.apply_discount_after_nc !== false) ? subtotalAfterNc : tot;

          // 2. Luego calcular Descuentos Pronto Pago y Otros Ajustes
          for (const it of da.items) {
            if (it.kind === 'NOTA_CREDITO') continue;
            const val = this.parseAmount(it.value);
            let amt = 0;
            if (it.mode === 'percent') {
              amt = Math.round(discountBase * (val / 100) * 100) / 100;
            } else {
              amt = val;
            }
            const maxAvail = Math.max(0, Math.round((tot - ncTotal - discTotal) * 100) / 100);
            amt = Math.max(0, Math.min(amt, maxAvail));
            it.computed_amount = Math.round(amt * 100) / 100;
            discTotal = Math.round((discTotal + it.computed_amount) * 100) / 100;
          }

          const totalDed = Math.round((ncTotal + discTotal) * 100) / 100;
          const net = Math.max(0, Math.round((tot - totalDed) * 100) / 100);

          da.nc_total = ncTotal;
          da.subtotal_after_nc = subtotalAfterNc;
          da.discount_total = discTotal;
          da.discount_amount = totalDed;
          da.net_to_pay = net;

          if (tot > 0) {
            const assistantCurr = da.currency || 'USD';
            if (assistantCurr === 'USD' && this.selectedAccountCurrency === 'VES') {
              this.form.amount_usd = net;
              this.recalculateExpenseUsd('usd');
            } else {
              this.form.amount_original = net;
              this.recalculateExpenseUsd('original');
            }
            if (this.isMultiPaymentExpense) {
              this.multiPaymentTotalUsd = this.selectedAccountCurrency === 'VES'
                ? this.parseAmount(this.form.amount_usd)
                : (assistantCurr === 'USD' ? net : this.parseAmount(this.form.amount_usd));
            }
          }
        },

        recalculateExpenseUsd(fromField = 'original') {
          const source = (fromField === 'rate') ? (this.expenseLastAmountSource || 'original') : fromField;
          if (fromField === 'original' || fromField === 'usd') {
            this.expenseLastAmountSource = fromField;
          }
          const rate = this.parseAmount(this.form.exchange_rate) || parseFloat(this.bcvRate) || 1.0;
          if (this.selectedAccountCurrency === 'VES') {
            if (source === 'original') {
              const orig = this.parseAmount(this.form.amount_original);
              this.form.amount_usd = Math.round((orig / rate) * 100) / 100;
            } else if (source === 'usd') {
              const usd = this.parseAmount(this.form.amount_usd);
              this.form.amount_original = Math.round((usd * rate) * 100) / 100;
            }
          } else {
            const orig = this.parseAmount(this.form.amount_original);
            this.form.amount_usd = orig;
          }
        },

        getExpensePayableAccounts() {
          return (this.accounts || []).filter(a => a.is_active && !a.only_income && !a.name.toUpperCase().includes('CASHEA'));
        },

        toggleMultiPaymentExpense() {
          this.isMultiPaymentExpense = !this.isMultiPaymentExpense;
          if (this.isMultiPaymentExpense) {
            const currentUsd = this.parseAmount(this.form.amount_usd) || this.parseAmount(this.form.amount_original);
            if (!this.parseAmount(this.multiPaymentTotalUsd) && currentUsd > 0) {
              this.multiPaymentTotalUsd = currentUsd;
            }
            if (!this.expensePayments || this.expensePayments.length === 0) {
              const payable = this.getExpensePayableAccounts();
              const defaultAccId = this.form.account_id || (payable[0] ? payable[0].id : null);
              this.expensePayments = [
                {
                  account_id: defaultAccId,
                  amount_original: this.form.amount_original || '',
                  exchange_rate: this.parseAmount(this.form.exchange_rate) || this.bcvRate || 1.0,
                  reference_number: this.form.reference_number || ''
                },
                {
                  account_id: payable[1] ? payable[1].id : defaultAccId,
                  amount_original: '',
                  exchange_rate: this.bcvRate || 1.0,
                  reference_number: ''
                }
              ];
            }
          }
        },

        addExpensePaymentLeg() {
          const payable = this.getExpensePayableAccounts();
          const idx = (this.expensePayments || []).length;
          const defaultAccId = payable.length > 0
            ? payable[idx % payable.length].id
            : this.form.account_id;
          this.expensePayments.push({
            account_id: defaultAccId,
            amount_original: '',
            exchange_rate: this.bcvRate || 1.0,
            reference_number: ''
          });
        },

        setExpensePaymentLegsCount(targetCount) {
          const count = Math.max(2, Math.min(25, parseInt(targetCount) || 2));
          if (!this.expensePayments) this.expensePayments = [];
          while (this.expensePayments.length < count) {
            this.addExpensePaymentLeg();
          }
          while (this.expensePayments.length > count) {
            this.expensePayments.pop();
          }
        },

        fillRemainingIntoLeg(idx) {
          const leg = (this.expensePayments || [])[idx];
          if (!leg) return;
          const currentLegUsd = this.getLegUsdAmount(leg);
          const remaining = this.getMultiPaymentRemainingUsd();
          const neededUsd = Math.round((currentLegUsd + remaining) * 100) / 100;
          if (neededUsd <= 0) return;
          if (this.getLegCurrency(leg) === 'VES') {
            const rate = this.parseAmount(leg.exchange_rate) || parseFloat(this.bcvRate) || 1.0;
            leg.amount_original = (Math.round((neededUsd * rate) * 100) / 100).toFixed(2);
          } else {
            leg.amount_original = neededUsd.toFixed(2);
          }
        },

        removeExpensePaymentLeg(idx) {
          if (this.expensePayments.length > 1) {
            this.expensePayments.splice(idx, 1);
          }
        },

        getLegCurrency(leg) {
          const acc = (this.accounts || []).find(a => a.id == leg.account_id);
          return acc ? acc.currency : 'USD';
        },

        getLegUsdAmount(leg) {
          const amt = this.parseAmount(leg.amount_original);
          if (this.getLegCurrency(leg) === 'VES') {
            const rate = this.parseAmount(leg.exchange_rate) || parseFloat(this.bcvRate) || 1.0;
            return Math.round((amt / rate) * 100) / 100;
          }
          return Math.round(amt * 100) / 100;
        },

        getMultiPaymentCoveredUsd() {
          return Math.round((this.expensePayments || []).reduce((sum, leg) => sum + this.getLegUsdAmount(leg), 0) * 100) / 100;
        },

        getMultiPaymentRemainingUsd() {
          const target = this.parseAmount(this.multiPaymentTotalUsd);
          return Math.round((target - this.getMultiPaymentCoveredUsd()) * 100) / 100;
        },

        setMultiPaymentCurrency(curr) {
          this.multiPaymentCurrency = curr;
          if (!this.parseAmount(this.multiPaymentRate)) {
            this.multiPaymentRate = this.parseAmount(this.form.exchange_rate) || this.bcvRate || 1.0;
          }
          if (curr === 'VES') {
            const usd = this.parseAmount(this.multiPaymentTotalUsd);
            const rate = this.parseAmount(this.multiPaymentRate) || this.bcvRate || 1.0;
            if (!this.parseAmount(this.multiPaymentTotalVes) && usd > 0 && rate > 0) {
              this.multiPaymentTotalVes = (Math.round(usd * rate * 100) / 100).toFixed(2);
            } else {
              this.recalcMultiPaymentFromVes();
            }
          }
        },

        recalcMultiPaymentFromVes() {
          if (this.multiPaymentCurrency !== 'VES') return;
          const ves = this.parseAmount(this.multiPaymentTotalVes);
          const rate = this.parseAmount(this.multiPaymentRate) || this.bcvRate || 1.0;
          this.multiPaymentTotalUsd = rate > 0 ? (Math.round((ves / rate) * 100) / 100) : 0;
        },

        async executeBatchExpense() {
          if (this.isSubmittingMovement) return;
          const totalUsd = this.parseAmount(this.multiPaymentTotalUsd);
          if (totalUsd <= 0) {
            this.showToast('warning', 'Monto Global Inválido', 'Ingrese el monto global a pagar en $ USD.');
            return;
          }
          if (this.form.subtype === 'GASTO_OPERATIVO' && !this.form.category_id) {
            this.showToast('warning', 'Partida Requerida', 'Por favor seleccione la Partida Presupuestaria del gasto.');
            return;
          }

          const validLegs = [];
          for (let i = 0; i < (this.expensePayments || []).length; i++) {
            const leg = this.expensePayments[i];
            const amt = this.parseAmount(leg.amount_original);
            if (amt <= 0) {
              this.showToast('warning', `Tramo #${i + 1} Inválido`, 'Todos los tramos deben tener un monto mayor a cero (o elimine los vacíos).');
              return;
            }
            const curr = this.getLegCurrency(leg);
            const rate = curr === 'VES' ? (this.parseAmount(leg.exchange_rate) || parseFloat(this.bcvRate) || 1.0) : 1.0;
            validLegs.push({
              account_id: parseInt(leg.account_id),
              amount_original: amt,
              exchange_rate: rate,
              amount_usd: this.getLegUsdAmount(leg),
              reference_number: (leg.reference_number || '').trim()
            });
          }

          const covered = this.getMultiPaymentCoveredUsd();
          if (Math.abs(covered - totalUsd) > 0.05) {
            this.showToast('warning', 'Montos No Cuadran', `Los tramos suman $${this.formatNumber(covered)} y el monto global es $${this.formatNumber(totalUsd)}.`);
            return;
          }

          const subLabel = (this.form.subtype || '').replace(/_/g, ' ');
          const summaryLines = validLegs.map((l, idx) => {
            const acc = (this.accounts || []).find(a => a.id == l.account_id);
            return `  ${idx + 1}. ${acc ? acc.name : 'Cuenta'}: ${acc ? acc.currency : ''} ${this.formatNumber(l.amount_original)} ($${this.formatNumber(l.amount_usd)}) | Ref: ${l.reference_number || 'S/R'}`;
          }).join('\n');

          if (!confirm(`¿Confirma registrar este PAGO MÚLTIPLE (${subLabel})?\n\n• Beneficiario: ${this.form.beneficiary || 'N/A'}\n• Total Global: $${this.formatNumber(totalUsd)}\n• Desglose:\n${summaryLines}`)) {
            return;
          }

          this.isSubmittingMovement = true;
          try {
            const token = this.getToken();
            const isRetActive = this.retentionAssistant && this.retentionAssistant.active;
            const retAmt = isRetActive ? (this.retentionAssistant.total_retention || 0) : 0;
            const retProof = isRetActive ? (this.retentionAssistant.proof_number || '') : '';

            let extraDesc = '';
            if (isRetActive && retAmt > 0) {
              extraDesc += ` [Retención SENIAT: Factura: ${this.retentionAssistant.total_invoice} | Ret. IVA: ${this.retentionAssistant.ret_iva_amt} | Ret. ISLR: ${this.retentionAssistant.ret_islr_amt}]`;
            }
            extraDesc += this.buildDeductionsDescriptionSuffix();

            const res = await fetch('/api/transactions/batch-expense', {
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify({
                date: this.form.date,
                subtype: this.form.subtype,
                category_id: this.form.category_id ? parseInt(this.form.category_id) : null,
                total_invoice_usd: totalUsd,
                invoice_date: this.form.invoice_date || null,
                beneficiary: this.form.beneficiary || '',
                description: (this.form.description || '') + extraDesc,
                tax_retention_amount: retAmt,
                tax_retention_proof: retProof,
                payments: validLegs
              })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al guardar pagos múltiples');

            this.showToast('success', '¡Pagos Múltiples Registrados!', `Se registraron ${data.count} tramos por un total de $${this.formatNumber(data.total_usd)}.`);
            this.isMultiPaymentExpense = false;
            this.multiPaymentTotalUsd = '';
            this.multiPaymentTotalVes = '';
            this.multiPaymentCurrency = 'USD';
            this.expensePayments = [];
            this.form.amount_original = '';
            this.form.amount_usd = 0;
            this.form.reference_number = '';
            this.form.beneficiary = '';
            this.form.description = '';
            if (this.retentionAssistant) this.retentionAssistant.active = false;
            if (this.discountAssistant) {
              this.discountAssistant.active = false;
              this.discountAssistant.total_invoice = '';
              this.discountAssistant.items = [{ kind: 'PRONTO_PAGO', mode: 'percent', value: '', doc_ref: '', computed_amount: 0 }];
              this.discountAssistant.nc_total = 0;
              this.discountAssistant.subtotal_after_nc = 0;
              this.discountAssistant.discount_total = 0;
              this.discountAssistant.discount_amount = 0;
              this.discountAssistant.net_to_pay = 0;
            }
            await this.loadTransactions();
            await this.loadAccounts();
            if (typeof this.loadLiveMonitor === 'function') await this.loadLiveMonitor();
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          } finally {
            this.isSubmittingMovement = false;
          }
        },

        async submitMovement() {
          if (this.isSubmittingMovement) return;

          if (this.isMultiPaymentExpense && this.form.movement_type === 'EGRESO') {
            await this.executeBatchExpense();
            return;
          }

          const amt = this.parseAmount(this.form.amount_original);
          if (isNaN(amt) || amt <= 0) {
            this.showToast('warning', 'Monto Inválido', 'Por favor ingrese un monto mayor a cero.');
            return;
          }
          this.form.amount_original = amt;
          
          if (this.form.movement_type === 'TRANSFERENCIA') {
            if (!this.form.destination_account_id) {
              this.showToast('warning', 'Cuenta Destino Requerida', 'Por favor seleccione la cuenta bancaria o caja destino.');
              this.isSubmittingMovement = false;
              return;
            }
            this.transferForm.source_account_id = this.form.account_id;
            this.transferForm.destination_account_id = this.form.destination_account_id;
            this.transferForm.source_amount = this.form.amount_original;
            this.transferForm.date = this.form.date;
            this.transferForm.reference_number = this.form.reference_number;
            this.transferForm.description = this.form.description || 'Traspaso entre cuentas';
            try {
              await this.executeTransfer();
            } finally {
              this.isSubmittingMovement = false;
            }
            this.form.amount_original = '';
            this.form.reference_number = '';
            this.form.description = '';
            return;
          }

          if (this.form.subtype === 'GASTO_OPERATIVO' && !this.form.category_id) {
            this.showToast('warning', 'Partida Requerida', 'Por favor seleccione la Partida Presupuestaria del gasto.');
            return;
          }
          
          await this.executeSubmitTransaction();
        },

        prepareSubmitTransaction() {
          this.submitMovement();
        },

        async executeSubmitTransaction() {
          if (this.isSubmittingMovement) return;
          this.isSubmittingMovement = true;
          this.showConfirmModal = false;
          try {
            const token = this.getToken();
            if (!token) {
              this.showToast('error', 'Sesión Expirada', 'Su sesión ha expirado. Por favor inicie sesión nuevamente.');
              return;
            }

            const currentAcc = (this.accounts || []).find(a => a.id == this.form.account_id);
            const curr = (currentAcc && currentAcc.currency) || this.selectedAccountCurrency || 'USD';

            // Confirmación previa de seguridad (evita guardado accidental por presionar Enter)
            const subLabel = (this.form.subtype || '').replace(/_/g, ' ');
            const confMsg = `¿Confirma registrar este movimiento (${subLabel})?\n\n• Beneficiario / Proveedor: ${this.form.beneficiary || 'N/A'}\n• Monto: ${curr} ${this.form.amount_original}\n• Concepto: ${this.form.description || 'Sin descripción'}`;
            if (!confirm(confMsg)) {
              this.isSubmittingMovement = false;
              return;
            }

            const isRetActive = this.retentionAssistant && this.retentionAssistant.active;
            const retAmt = isRetActive ? (this.retentionAssistant.total_retention || 0) : 0;
            const retProof = isRetActive ? (this.retentionAssistant.proof_number || '') : '';
            
            let extraDesc = '';
            if (isRetActive && retAmt > 0) {
              extraDesc += ` [Retención SENIAT: Factura: ${this.retentionAssistant.total_invoice} | Ret. IVA: ${this.retentionAssistant.ret_iva_amt} | Ret. ISLR: ${this.retentionAssistant.ret_islr_amt} | Neto Pagado: ${this.form.amount_original}]`;
            }
            extraDesc += this.buildDeductionsDescriptionSuffix();

            const finalRate = (curr === 'VES') ? (parseFloat(this.form.exchange_rate) || parseFloat(this.bcvRate) || 1.0) : 1.0;
            const finalUsd = (curr === 'VES') ? (parseFloat(this.form.amount_usd) || (Math.round((parseFloat(this.form.amount_original) / finalRate) * 100) / 100)) : parseFloat(this.form.amount_original);
            const savedDate = this.form.date;

            const payload = {
              date: this.form.date,
              movement_type: this.form.movement_type,
              subtype: this.form.subtype,
              account_id: this.form.account_id,
              category_id: this.form.category_id ? parseInt(this.form.category_id) : null,
              amount_original: parseFloat(this.form.amount_original),
              currency: curr,
              exchange_rate: finalRate,
              amount_usd: finalUsd,
              reference_number: this.form.reference_number || '',
              invoice_date: this.form.invoice_date || null,
              beneficiary: this.form.beneficiary || '',
              description: (this.form.description || '') + extraDesc,
              tax_retention_amount: retAmt,
              tax_retention_proof: retProof
            };

            const res = await fetch('/api/transactions', {
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify(payload)
            });

            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al guardar');

            this.showToast('success', '¡Guardado Exitoso!', `El movimiento fue registrado correctamente para la fecha ${savedDate}.`);
            this.form.amount_original = '';
            this.form.amount_usd = 0;
            this.form.reference_number = '';
            this.form.beneficiary = '';
            this.form.description = '';
            
            if (this.retentionAssistant) {
              this.retentionAssistant.active = false;
              this.retentionAssistant.total_invoice = '';
              this.retentionAssistant.tax_base = '';
              this.retentionAssistant.calc_iva = 0;
              this.retentionAssistant.ret_iva_amt = 0;
              this.retentionAssistant.ret_islr_amt = 0;
              this.retentionAssistant.total_retention = 0;
              this.retentionAssistant.net_to_pay = 0;
              this.retentionAssistant.proof_number = '';
            }

            if (this.discountAssistant) {
              this.discountAssistant.active = false;
              this.discountAssistant.total_invoice = '';
              this.discountAssistant.items = [{ kind: 'PRONTO_PAGO', mode: 'percent', value: '', doc_ref: '', computed_amount: 0 }];
              this.discountAssistant.nc_total = 0;
              this.discountAssistant.subtotal_after_nc = 0;
              this.discountAssistant.discount_total = 0;
              this.discountAssistant.discount_amount = 0;
              this.discountAssistant.net_to_pay = 0;
            }

            if (savedDate) {
              this.filterDate = savedDate;
            }

            await this.loadAccounts();
            await this.loadCategories();
            await this.loadTransactions();
            if (this.currentUser?.role === 'administradora' || this.currentUser?.role === 'directivo') {
              await this.loadCashFlowAll();
            }
          } catch (err) {
            this.showToast('error', 'Error en Registro', err.message);
          } finally {
            this.isSubmittingMovement = false;
          }
        },

        async executeTransfer() {
          if (this.isSubmittingMovement) return;
          this.isSubmittingMovement = true;
          try {
            const token = this.getToken();
            if (!token) {
              this.showToast('error', 'Sesión Expirada', 'Su sesión ha expirado. Por favor inicie sesión nuevamente.');
              return;
            }
            const res = await fetch('/api/transactions/transfer', {
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify(this.transferForm)
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al traspasar');

            this.showTransferModal = false;
            this.showToast('success', 'Traspaso Exitoso', 'Los fondos fueron transferidos con partida doble contable.');
            await this.loadAccounts();
            await this.loadTransactions();
            if (this.currentUser?.role === 'administradora' || this.currentUser?.role === 'directivo') {
              await this.loadCashFlowAll();
            }
          } catch (err) {
            this.showToast('error', 'Error en Traspaso', err.message);
          } finally {
            this.isSubmittingMovement = false;
          }
        },

        async verifyTransaction(id) {
          const token = this.getToken();
          try {
            const res = await fetch('/api/transactions/' + id + '/verify', {
              method: 'PATCH',
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.showToast('success', 'Verificado', 'El movimiento fue auditado y aprobado.');
              await this.loadTransactions();
            }
          } catch (err) {
            console.error(err);
          }
        },

        async cancelTransaction(id) {
          if (!confirm('¿Está seguro de anular este movimiento? Se revertirá en los saldos.')) return;
          const token = this.getToken();
          try {
            const res = await fetch('/api/transactions/' + id, {
              method: 'DELETE',
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.showToast('warning', 'Anulado', 'El movimiento fue anulado.');
              await this.loadAccounts();
              await this.loadTransactions();
              await this.loadCategories();
              if (this.currentUser?.role === 'administradora' || this.currentUser?.role === 'directivo') {
                await this.loadCashFlowAll();
              }
            }
          } catch (err) {
            console.error(err);
          }
        },

        openEditTransactionModal(item) {
          this.editingTx = item;
          let baseDesc = item.description || '';

          // Detectar si ya tiene un descuento de pronto pago en la descripción
          const discRegex = /\[Descuento Pronto Pago:\s*-?([\d.]+)(%?)\s*\(Monto:\s*([\d.]+)\)\s*\|\s*Factura:\s*([\d.]+)\s*\|\s*Neto Pagado:\s*([\d.]+)\]/i;
          const match = baseDesc.match(discRegex);

          if (match) {
            this.editingTxDiscount = {
              active: true,
              discount_type: match[2] === '%' ? 'percent' : 'amount',
              discount_value: match[1],
              discount_amount: parseFloat(match[3]) || 0,
              total_invoice: match[4],
              net_to_pay: parseFloat(match[5]) || (item.amount_original || 0)
            };
            baseDesc = baseDesc.replace(discRegex, '').trim();
          } else {
            this.editingTxDiscount = {
              active: false,
              total_invoice: item.amount_original ? String(item.amount_original) : '',
              discount_type: 'percent',
              discount_value: '',
              discount_amount: 0,
              net_to_pay: item.amount_original || 0
            };
          }

          this.editingTxForm = {
            date: item.date ? String(item.date).slice(0, 10) : '',
            invoice_date: item.invoice_date ? String(item.invoice_date).slice(0, 10) : '',
            subtype: item.subtype || '',
            beneficiary: item.beneficiary || item.client_name || '',
            client_rif: item.client_rif || '',
            doc_type: item.doc_type || 'FACTURA_FISCAL',
            doc_number: item.doc_number || '',
            reference_number: item.reference_number || '',
            description: baseDesc,
            amount_original: (item.is_credit && item.credit_original_amount_usd > 0) ? item.credit_original_amount_usd : (item.amount_original || ''),
            currency: item.currency || 'USD',
            exchange_rate: item.exchange_rate && item.exchange_rate > 1 ? item.exchange_rate : '',
            account_id: item.account_id || '',
            category_id: item.category_id || '',
            tax_retention_amount: (item.tax_retention_amount && parseFloat(item.tax_retention_amount) > 0) ? item.tax_retention_amount : '',
            tax_retention_proof: item.tax_retention_proof || '',
            edit_reason: ''
          };
          this.showEditTransactionModal = true;
        },

        applyEditRetentionDeduction() {
          const gross = parseFloat(String(this.editingTxForm.amount_original || '0').replace(',', '.')) || 0;
          const ret = parseFloat(String(this.editingTxForm.tax_retention_amount || '0').replace(',', '.')) || 0;
          if (gross <= 0 || ret <= 0 || ret >= gross) {
            this.showToast('warning', 'Verifique montos', 'Ingrese primero el monto total de la factura y un monto retenido menor al total.');
            return;
          }
          const net = Math.round((gross - ret) * 100) / 100;
          this.editingTxForm.amount_original = net;
          this.showToast('info', 'Neto Calculado', `Salida neta de banco/caja ajustada a ${net.toFixed(2)} (Retención: ${ret.toFixed(2)}).`);
        },

        toggleEditDiscountAssistant() {
          if (!this.editingTxDiscount) {
            this.editingTxDiscount = {
              active: false,
              total_invoice: this.editingTxForm.amount_original ? String(this.editingTxForm.amount_original) : '',
              discount_type: 'percent',
              discount_value: '',
              discount_amount: 0,
              net_to_pay: this.editingTxForm.amount_original || 0
            };
          }
          this.editingTxDiscount.active = !this.editingTxDiscount.active;
          if (this.editingTxDiscount.active) {
            if (!this.editingTxDiscount.total_invoice && this.editingTxForm.amount_original) {
              this.editingTxDiscount.total_invoice = String(this.editingTxForm.amount_original);
            }
            this.recalculateEditDiscount();
          }
        },

        recalculateEditDiscount() {
          if (!this.editingTxDiscount || !this.editingTxDiscount.active) return;
          const tot = parseFloat(String(this.editingTxDiscount.total_invoice || '0').replace(',', '.')) || 0;
          const val = parseFloat(String(this.editingTxDiscount.discount_value || '0').replace(',', '.')) || 0;
          let discAmt = 0;
          if (this.editingTxDiscount.discount_type === 'percent') {
            discAmt = Math.round(tot * (val / 100) * 100) / 100;
          } else {
            discAmt = Math.min(tot, val);
          }
          const net = Math.max(0, Math.round((tot - discAmt) * 100) / 100);
          this.editingTxDiscount.discount_amount = discAmt;
          this.editingTxDiscount.net_to_pay = net;
          if (net > 0) {
            this.editingTxForm.amount_original = net;
          }
        },

        async saveEditedTransaction() {
          if (!this.editingTx) return;
          if (!this.editingTxForm.edit_reason || !this.editingTxForm.edit_reason.trim()) {
            this.showToast('error', 'Motivo Obligatorio', 'Debe indicar obligatoriamente el motivo de la corrección para la bitácora de auditoría.');
            return;
          }
          const canReclassify = this.editingTx.movement_type === 'EGRESO' && ['GASTO_OPERATIVO', 'PAGO_PROVEEDOR'].includes(this.editingTx.subtype);
          const effectiveSubtype = canReclassify ? (this.editingTxForm.subtype || this.editingTx.subtype) : this.editingTx.subtype;
          if (canReclassify && effectiveSubtype === 'GASTO_OPERATIVO' && !this.editingTxForm.category_id) {
            this.showToast('error', 'Partida Requerida', 'Para reclasificar como Gasto Operativo debe seleccionar la Partida Presupuestaria.');
            return;
          }
          this.isSavingEditTx = true;
          try {
            const token = this.getToken();

            let finalDesc = this.editingTxForm.description ? this.editingTxForm.description.trim() : '';
            finalDesc = finalDesc.replace(/\[Descuento Pronto Pago:[^\]]+\]/gi, '').trim();

            if (this.editingTxDiscount && this.editingTxDiscount.active && this.editingTxDiscount.discount_amount > 0) {
              const dLabel = this.editingTxDiscount.discount_type === 'percent' ? `${this.editingTxDiscount.discount_value}%` : `${this.editingTxDiscount.discount_value}`;
              finalDesc += ` [Descuento Pronto Pago: -${dLabel} (Monto: ${this.editingTxDiscount.discount_amount}) | Factura: ${this.editingTxDiscount.total_invoice} | Neto Pagado: ${this.editingTxForm.amount_original}]`;
            }

            const payload = {
              date: this.editingTxForm.date || this.editingTx.date,
              invoice_date: this.editingTxForm.invoice_date || null,
              beneficiary: this.editingTxForm.beneficiary,
              client_rif: this.editingTxForm.client_rif !== undefined ? this.editingTxForm.client_rif : undefined,
              doc_type: this.editingTxForm.doc_type || this.editingTx.doc_type,
              doc_number: this.editingTxForm.doc_number,
              reference_number: this.editingTxForm.reference_number,
              description: finalDesc,
              amount_original: parseFloat(this.editingTxForm.amount_original) || this.editingTx.amount_original,
              currency: this.editingTxForm.currency || this.editingTx.currency,
              exchange_rate: parseFloat(String(this.editingTxForm.exchange_rate || '').replace(',', '.')) || undefined,
              account_id: parseInt(this.editingTxForm.account_id) || this.editingTx.account_id,
              category_id: effectiveSubtype === 'PAGO_PROVEEDOR'
                ? null
                : (this.editingTxForm.category_id ? parseInt(this.editingTxForm.category_id) : this.editingTx.category_id),
              tax_retention_amount: parseFloat(String(this.editingTxForm.tax_retention_amount || '0').replace(',', '.')) || 0.0,
              tax_retention_proof: (this.editingTxForm.tax_retention_proof || '').trim(),
              edit_reason: this.editingTxForm.edit_reason.trim()
            };
            if (canReclassify && effectiveSubtype !== this.editingTx.subtype) {
              payload.subtype = effectiveSubtype;
            }
            const res = await fetch('/api/transactions/' + this.editingTx.id, {
              method: 'PATCH',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify(payload)
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al actualizar');
            this.showToast('success', 'Movimiento Corregido', `Se corrigió el movimiento #${this.editingTx.id} con registro en auditoría.`);
            this.showEditTransactionModal = false;
            await this.loadTransactions();
            await this.loadAccounts();
            if (typeof this.loadLiveMonitor === 'function') {
              await this.loadLiveMonitor();
            }
            if (typeof this.loadSalesAccumulated === 'function') {
              await this.loadSalesAccumulated();
            }
            if (typeof this.loadDirectorKpis === 'function') {
              await this.loadDirectorKpis();
            }
            if (typeof this.loadCashFlowAll === 'function' && (this.currentUser?.role === 'administradora' || this.currentUser?.role === 'directivo')) {
              await this.loadCashFlowAll();
            }
          } catch (err) {
            this.showToast('error', 'Error al Guardar', err.message);
          } finally {
            this.isSavingEditTx = false;
          }
        },

};
