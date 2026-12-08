// Modulo TEV: TEVPosSales
window.TEVPosSales = {
        onAccountChange() {
          const acc = this.accounts.find(a => a.id === this.form.account_id);
          if (acc) {
            this.selectedAccountCurrency = acc.currency;
            this.form.currency = acc.currency;
            if (acc.currency === 'VES') {
              if (this.form.subtype !== 'CAMBIO_DIVISAS') {
                this.form.exchange_rate = this.bcvRate || 827.74;
              }
            } else {
              this.form.exchange_rate = 1.0;
            }
          }
        },

        setFormType(movType, subType) {
          this.form.movement_type = movType;
          this.form.subtype = subType;
          if (subType === 'VENTA_DIARIA') {
            this.form.beneficiary = 'Ventas Mostrador - Tienda Valencia';
            this.form.description = 'Cierre de ventas total de la jornada';
          }
        },

        getFormTitle() {
          const map = {
            'GASTO_OPERATIVO': 'Registro de Gasto Operativo (Partida)',
            'PAGO_PROVEEDOR': 'Registro de Pago a Proveedor',
            'VENTA_DIARIA': 'Cierre de Venta Diaria (Total del Día / Z)',
            'COBRO_CXC': 'Registro de Cobro de Cuenta por Cobrar'
          };
          return map[this.form.subtype] || 'Registro de Movimiento';
        },

        formatRetentionInput(targetForm) {
          if (!this[targetForm]) return;
          let val = (this[targetForm].tax_retention_proof || '').trim();
          if (!val) return;
          let digits = val.replace(/\D/g, '');
          
          if (digits.length === 14) {
            this[targetForm].tax_retention_proof = digits;
            return;
          }
          
          let parts = val.split(/[-/.\s]+/);
          if (parts.length === 3) {
            let yr = parseInt(parts[0], 10);
            let mo = parseInt(parts[1], 10);
            let seq = parseInt(parts[2], 10);
            if (!isNaN(yr) && !isNaN(mo) && !isNaN(seq) && yr >= 2000 && yr <= 2099 && mo >= 1 && mo <= 12) {
              this[targetForm].tax_retention_proof = `${yr.toString().padStart(4, '0')}${mo.toString().padStart(2, '0')}${seq.toString().padStart(8, '0')}`;
              return;
            }
          }
          
          if (digits.length >= 7 && digits.length < 14) {
            let yr = parseInt(digits.substring(0, 4), 10);
            let mo = parseInt(digits.substring(4, 6), 10);
            let seq = parseInt(digits.substring(6), 10);
            if (!isNaN(yr) && !isNaN(mo) && !isNaN(seq) && yr >= 2000 && yr <= 2099 && mo >= 1 && mo <= 12) {
              this[targetForm].tax_retention_proof = `${yr.toString().padStart(4, '0')}${mo.toString().padStart(2, '0')}${seq.toString().padStart(8, '0')}`;
              return;
            }
          }
        },

        getRetentionValidationStatus(proof, retType) {
          const isIslr = (retType && String(retType).toUpperCase().includes('ISLR'))
            || (proof && /^(ISLR|PAG)/i.test(proof.trim()));
          if (!proof || !proof.trim()) {
            return {
              valid: false,
              message: isIslr
                ? 'ISLR (Decreto 1.808): Ingrese el N° de Pago o Comprobante de Profit (ej: 3324 o ISLR-3324)'
                : 'IVA (Providencia 0049): 14 dígitos AAAAMMCCCCCCCC | ISLR: ej. ISLR-3324'
            };
          }
          let trimmed = proof.trim();
          let clean = trimmed.replace(/\D/g, '');
          if (clean.length === 14) {
            let yr = parseInt(clean.substring(0, 4), 10);
            let mo = parseInt(clean.substring(4, 6), 10);
            let seq = clean.substring(6);
            if (yr < 2000 || yr > 2099) return { valid: false, message: `Año fiscal ${yr} fuera de rango (2000-2099)` };
            if (mo < 1 || mo > 12) return { valid: false, message: `Mes ${mo} inválido (debe ser 01 a 12)` };
            return { valid: true, message: `✓ Comprobante Válido: Año ${yr} | Mes ${mo.toString().padStart(2, '0')} | N° ${seq}` };
          }
          if (isIslr && clean.length >= 1 && trimmed.length <= 24) {
            return { valid: true, message: `✓ Comprobante ISLR válido (Decreto 1.808 — Ref: ${trimmed.toUpperCase()})` };
          }
          return { valid: false, message: `${clean.length}/14 dígitos (IVA exige 14 dígitos; si es ISLR escriba ISLR-XXXX o elija preset ISLR)` };
        },

        applyRetentionPreset(type) {
          const total = parseFloat(this.liveSaleForm.amount_original || 0);
          if (total <= 0) {
            this.showToast('warning', 'Monto Requerido', 'Ingrese primero el monto total de la Factura Fiscal para calcular la retención.');
            return;
          }
          const base = total / 1.16;
          const iva = base * 0.16;
          if (type === '75_IVA') {
            this.liveSaleForm.retention_type = 'IVA';
            this.liveSaleForm.tax_retention_amount = parseFloat((iva * 0.75).toFixed(2));
            this.showToast('info', 'Retención Aplicada', `75% del IVA: $${this.liveSaleForm.tax_retention_amount.toFixed(2)} USD`);
          } else if (type === '100_IVA') {
            this.liveSaleForm.retention_type = 'IVA';
            this.liveSaleForm.tax_retention_amount = parseFloat((iva * 1.00).toFixed(2));
            this.showToast('info', 'Retención Aplicada', `100% del IVA: $${this.liveSaleForm.tax_retention_amount.toFixed(2)} USD`);
          } else if (type === '2_ISLR') {
            this.liveSaleForm.retention_type = 'ISLR';
            this.liveSaleForm.tax_retention_amount = parseFloat((base * 0.02).toFixed(2));
            this.showToast('info', 'Retención Aplicada', `2% ISLR sobre Base: $${this.liveSaleForm.tax_retention_amount.toFixed(2)} USD`);
          } else if (type === '5_ISLR') {
            this.liveSaleForm.retention_type = 'ISLR';
            this.liveSaleForm.tax_retention_amount = parseFloat((base * 0.05).toFixed(2));
            this.showToast('info', 'Retención Aplicada', `5% ISLR sobre Base: $${this.liveSaleForm.tax_retention_amount.toFixed(2)} USD`);
          }
        },

        getRetentionCalculations() {
          const total = parseFloat(this.liveSaleForm.amount_original || 0);
          const retAmt = parseFloat(this.liveSaleForm.tax_retention_amount || 0);
          if (total <= 0) return { base: '0.00', iva: '0.00', pctIva: '0.0', pctTotal: '0.0', netToPay: 0 };
          const base = total / 1.16;
          const iva = base * 0.16;
          const pctIva = iva > 0 ? ((retAmt / iva) * 100) : 0;
          const pctTotal = (retAmt / total) * 100;
          const netToPay = Math.max(0, total - retAmt);
          return {
            base: base.toFixed(2),
            iva: iva.toFixed(2),
            pctIva: pctIva.toFixed(1),
            pctTotal: pctTotal.toFixed(1),
            netToPay: netToPay
          };
        },

        getLiveSaleEffectiveRate() {
          const custom = parseFloat(String(this.liveSaleForm?.exchange_rate || '').replace(',', '.'));
          if (!isNaN(custom) && custom > 1) return custom;
          const bcv = parseFloat(this.bcvRate);
          return (!isNaN(bcv) && bcv > 100) ? bcv : 881.88;
        },

        getMixedPayableAccounts() {
          return (this.accounts || []).filter(a => a.is_active && a.account_type !== 'CXC' && a.account_type !== 'RETENCION_CLIENTE' && !a.name.toUpperCase().includes('SALDO A FAVOR'));
        },

        toggleMixedSale() {
          this.isMixedSale = !this.isMixedSale;
          if (this.isMixedSale) {
            this.liveSaleForm.is_credit = false;
            if (!this.mixedSalePayments || this.mixedSalePayments.length < 2) {
              this.setMixedSaleLegsCount(2);
            }
          }
        },

        setMixedSaleLegsCount(n) {
          const payable = this.getMixedPayableAccounts();
          const def1 = payable[0] ? payable[0].id : 1;
          const def2 = payable[1] ? payable[1].id : def1;
          const effRate = this.getLiveSaleEffectiveRate();
          const current = Array.isArray(this.mixedSalePayments) ? [...this.mixedSalePayments] : [];
          while (current.length < n) {
            const pickAcc = current.length === 0 ? def1 : (payable[current.length % Math.max(1, payable.length)]?.id || def2);
            current.push({ account_id: pickAcc, amount_original: '', exchange_rate: effRate, reference_number: '', pos_terminal: '', pos_lot_number: '' });
          }
          if (current.length > n) current.length = n;
          this.mixedSalePayments = current;
        },

        addMixedSaleLeg() {
          const payable = this.getMixedPayableAccounts();
          const pickAcc = payable[this.mixedSalePayments.length % Math.max(1, payable.length)]?.id || (payable[0]?.id || 1);
          this.mixedSalePayments.push({ account_id: pickAcc, amount_original: '', exchange_rate: this.getLiveSaleEffectiveRate(), reference_number: '', pos_terminal: '', pos_lot_number: '' });
        },

        removeMixedSaleLeg(idx) {
          if (this.mixedSalePayments.length > 2) this.mixedSalePayments.splice(idx, 1);
        },

        getMixedSaleTargetUsd() {
          const amt = this.parseAmount(this.liveSaleForm.amount_original);
          const rate = this.getLiveSaleEffectiveRate();
          const grossUsd = (this.liveSaleForm.currency === 'VES') ? (amt / rate) : amt;
          const rawRet = this.hasRetention ? (parseFloat(String(this.liveSaleForm.tax_retention_amount || '0').replace(',', '.')) || 0) : 0;
          const retUsd = (this.liveSaleForm.currency === 'VES') ? (rawRet / rate) : rawRet;
          return Math.max(0, Math.round((grossUsd - retUsd) * 100) / 100);
        },

        getMixedSaleLegUsd(leg) {
          if (!leg) return 0;
          const acc = (this.accounts || []).find(a => a.id === parseInt(leg.account_id, 10));
          const amt = this.parseAmount(leg.amount_original);
          if (amt <= 0) return 0;
          if (acc && acc.currency === 'VES') {
            const r = this.parseAmount(leg.exchange_rate) || this.getLiveSaleEffectiveRate();
            return r > 0 ? Math.round((amt / r) * 100) / 100 : 0;
          }
          return Math.round(amt * 100) / 100;
        },

        getMixedSaleCoveredUsd() {
          return Math.round((this.mixedSalePayments || []).reduce((s, l) => s + this.getMixedSaleLegUsd(l), 0) * 100) / 100;
        },

        getMixedSaleRemainingUsd() {
          return Math.round((this.getMixedSaleTargetUsd() - this.getMixedSaleCoveredUsd()) * 100) / 100;
        },

        fillMixedSaleRemaining(idx) {
          const leg = this.mixedSalePayments[idx];
          if (!leg) return;
          const othersUsd = (this.mixedSalePayments || []).reduce((s, l, i) => i === idx ? s : s + this.getMixedSaleLegUsd(l), 0);
          const remUsd = Math.max(0, Math.round((this.getMixedSaleTargetUsd() - othersUsd) * 100) / 100);
          const acc = (this.accounts || []).find(a => a.id === parseInt(leg.account_id, 10));
          if (acc && acc.currency === 'VES') {
            const r = this.parseAmount(leg.exchange_rate) || this.getLiveSaleEffectiveRate();
            leg.amount_original = (Math.round(remUsd * r * 100) / 100).toFixed(2);
          } else {
            leg.amount_original = remUsd.toFixed(2);
          }
        },

        async submitLiveSale() {
          if (this.isSubmittingSale) return;
          this.isSubmittingSale = true;

          const amt = this.parseAmount(this.liveSaleForm.amount_original);
          if (isNaN(amt) || amt <= 0) {
            this.showToast('warning', 'Monto Inválido', 'Por favor ingrese un monto mayor a $0.00 a cobrar.');
            this.isSubmittingSale = false;
            return;
          }
          this.liveSaleForm.amount_original = amt;

          // Conversión monetaria explícita antes de enviar (respeta tasa puntual sin tocar bcvRate global)
          const bcv = this.getLiveSaleEffectiveRate();
          if (this.liveSaleForm.currency === 'VES') {
            this.liveSaleForm.amount_usd = parseFloat((amt / bcv).toFixed(2));
            this.liveSaleForm.exchange_rate = bcv;
          } else {
            this.liveSaleForm.amount_usd = amt;
            this.liveSaleForm.exchange_rate = 1.0;
          }
          this.liveSaleForm.payment_method = this.paymentMethod || 'EFECTIVO_USD';

          if (!this.liveSaleForm.doc_number || !this.liveSaleForm.doc_number.trim()) {
            this.showToast('warning', 'N° Documento Requerido', 'Por favor ingrese el número de Factura o Nota de Entrega.');
            this.isSubmittingSale = false;
            return;
          }
          if (!this.liveSaleForm.client_name || !this.liveSaleForm.client_name.trim()) {
            this.showToast('warning', 'Cliente Requerido', 'Por favor ingrese el nombre del cliente o empresa.');
            this.isSubmittingSale = false;
            return;
          }

          // Validación de Nota de Crédito previa aplicada
          if (this.paymentMethod === 'NOTA_CREDITO' && this.liveSaleForm.doc_type !== 'DEVOLUCION' && this.liveSaleForm.doc_type !== 'NOTA_CREDITO') {
            if (!this.liveSaleForm.reference_number || !this.liveSaleForm.reference_number.trim()) {
              this.showToast('warning', 'N° Nota de Crédito Requerido', 'Por favor ingrese el número de la Nota de Crédito o Saldo a Favor previa aplicada.');
              this.isSubmittingSale = false;
              return;
            }
          }

          // Evitar que pos_terminal residual de una venta POS previa contamine pagos de transferencia o abonos de crédito
          if (this.paymentMethod !== 'POS' || this.liveSaleForm.is_credit) {
            this.liveSaleForm.pos_terminal = '';
            this.liveSaleForm.pos_lot_number = '';
          }

          // Asegurar cuenta de destino para la forma de pago seleccionada
          if (!this.liveSaleForm.is_credit && !this.liveSaleForm.account_id) {
            this.setPaymentMethod(this.paymentMethod || 'EFECTIVO_USD');
          }

          // Normalizar abono inicial de Cashea o Crédito si aplica
          if (this.liveSaleForm.is_credit || this.hasCasheaDownpayment) {
            const rawDown = String(this.liveSaleForm.initial_downpayment_amount || '0').replace(',', '.').trim();
            this.liveSaleForm.initial_downpayment_amount = parseFloat(rawDown) || 0;
          } else {
            this.liveSaleForm.initial_downpayment_amount = 0;
          }

          // Validación Estricta de Retención SENIAT (Exclusivo Facturas Fiscales)
          if (this.liveSaleForm.doc_type === 'FACTURA_FISCAL' && this.hasRetention) {
            const rawRet = String(this.liveSaleForm.tax_retention_amount || '0').replace(',', '.').trim();
            const retAmt = parseFloat(rawRet);
            this.liveSaleForm.tax_retention_amount = isNaN(retAmt) ? 0 : retAmt;
            this.formatRetentionInput('liveSaleForm');
            const proofVal = (this.liveSaleForm.tax_retention_proof || '').trim();

            if (isNaN(retAmt) || retAmt <= 0) {
              this.showToast('warning', 'Monto de Retención Inválido', 'El monto de retención debe ser mayor a $0.00.');
              this.isSubmittingSale = false;
              return;
            }
            if (retAmt >= amt) {
              this.showToast('error', 'Retención Excesiva', `El monto retenido ($${retAmt.toFixed(2)}) no puede ser mayor o igual al total de la venta ($${amt.toFixed(2)}).`);
              this.isSubmittingSale = false;
              return;
            }
            if (!proofVal) {
              this.showToast('warning', 'Comprobante Requerido', 'Debe indicar el Número de Comprobante SENIAT de 14 dígitos si aplicó una retención.');
              this.isSubmittingSale = false;
              return;
            }
            const status = this.getRetentionValidationStatus(proofVal, this.liveSaleForm.retention_type);
            if (!status.valid) {
              this.showToast('error', 'Comprobante Inválido', status.message || 'El comprobante debe tener exactamente 14 dígitos (AAAAMM00000000).');
              this.isSubmittingSale = false;
              return;
            }
          } else {
            this.liveSaleForm.tax_retention_amount = 0;
            this.liveSaleForm.tax_retention_proof = '';
          }

          if (!this.liveSaleForm.seller_code) {
            this.showToast('warning', 'Vendedor Requerido', 'Debe seleccionar el vendedor responsable de la operación.');
            this.isSubmittingSale = false;
            return;
          }

          const sellersNames = {
            '01': 'Oficina',
            '20': 'Oficina',
            '23': 'Orianna Montilla',
            '25': 'Daniel Zabala',
            '33': 'Henry',
            '39': 'Yurima',
            '44': 'Jenny'
          };
          this.liveSaleForm.seller_name = sellersNames[this.liveSaleForm.seller_code] || this.liveSaleForm.seller_name || '';

          const token = this.getToken();
          if (!token) {
            this.showToast('error', 'Sesión Expirada', 'Su sesión ha expirado. Por favor cierre sesión e ingrese nuevamente.');
            this.isSubmittingSale = false;
            return;
          }

          // Validar Cobro Mixto si está activo en venta de contado
          let mixedPayloadLegs = null;
          if (!this.liveSaleForm.is_credit && this.isMixedSale) {
            if (!this.mixedSalePayments || this.mixedSalePayments.length < 2) {
              this.showToast('warning', 'Cobro Mixto Incompleto', 'Debe ingresar al menos 2 vías de pago.');
              this.isSubmittingSale = false;
              return;
            }
            mixedPayloadLegs = [];
            for (let i = 0; i < this.mixedSalePayments.length; i++) {
              const leg = this.mixedSalePayments[i];
              const legAmt = this.parseAmount(leg.amount_original);
              if (isNaN(legAmt) || legAmt <= 0) {
                this.showToast('warning', `Vía #${i + 1} Inválida`, 'Cada vía de pago debe tener un monto mayor a cero.');
                this.isSubmittingSale = false;
                return;
              }
              const acc = (this.accounts || []).find(a => a.id === parseInt(leg.account_id, 10));
              mixedPayloadLegs.push({
                account_id: parseInt(leg.account_id, 10),
                amount_original: legAmt,
                exchange_rate: (acc && acc.currency === 'VES') ? (this.parseAmount(leg.exchange_rate) || bcv) : 1.0,
                reference_number: (leg.reference_number || '').trim(),
                pos_terminal: (acc && acc.name.toUpperCase().includes('POS')) ? acc.name : (leg.pos_terminal || null),
                pos_lot_number: (leg.pos_lot_number || '').trim() || null
              });
            }
            const remMixed = this.getMixedSaleRemainingUsd();
            if (Math.abs(remMixed) > 0.10) {
              this.showToast('warning', 'Cobro Mixto Descuadrado', `Falta o sobra $${remMixed.toFixed(2)} USD para cubrir el neto de la venta.`);
              this.isSubmittingSale = false;
              return;
            }
          }

          // Confirmación previa de seguridad (evita guardado accidental por presionar Enter)
          const docTypeLabel = this.liveSaleForm.doc_type === 'FACTURA_FISCAL' ? 'Factura Fiscal' : (this.liveSaleForm.doc_type === 'NOTA_ENTREGA' ? 'Nota de Entrega' : ((this.liveSaleForm.doc_type === 'NOTA_CREDITO' || this.liveSaleForm.doc_type === 'DEVOLUCION') ? 'Nota de Crédito' : this.liveSaleForm.doc_type));
          const confirmMsg = `¿Confirma registrar esta ${docTypeLabel}?\n\n• Documento: ${this.liveSaleForm.doc_number}\n• Cliente: ${this.liveSaleForm.client_name}\n• Vendedor: ${this.liveSaleForm.seller_name} (${this.liveSaleForm.seller_code})\n• Monto: $${parseFloat(this.liveSaleForm.amount_usd || amt).toFixed(2)} (${this.liveSaleForm.currency === 'VES' ? 'Bs. ' + amt.toFixed(2) : '$' + amt.toFixed(2)})\n• Método: ${this.liveSaleForm.payment_method}`;
          if (!confirm(confirmMsg)) {
            this.isSubmittingSale = false;
            return;
          }

          try {
            const payload = {
              ...this.liveSaleForm,
              account_id: this.liveSaleForm.account_id ? parseInt(this.liveSaleForm.account_id, 10) : null,
              initial_downpayment_account_id: this.liveSaleForm.initial_downpayment_account_id ? parseInt(this.liveSaleForm.initial_downpayment_account_id, 10) : null,
              exchange_rate: bcv,
              is_mixed: Boolean(!this.liveSaleForm.is_credit && this.isMixedSale && mixedPayloadLegs),
              payments: (!this.liveSaleForm.is_credit && this.isMixedSale && mixedPayloadLegs) ? mixedPayloadLegs : null
            };
            const res = await fetch('/api/sales/live', {
              method: 'POST',
              headers: {
                'Authorization': 'Bearer ' + token,
                'Content-Type': 'application/json'
              },
              body: JSON.stringify(payload)
            });

            let d = null;
            try {
              d = await res.json();
            } catch (jsonErr) {
              if (!res.ok) {
                this.showToast('error', 'Error del Servidor', `El servidor respondió con código ${res.status}.`);
                return;
              }
            }

            if (res.ok && d) {
              this.showToast('success', '¡Venta Registrada Exitosamente!', d.message || 'Cobro registrado correctamente.');
              this.clearSaleDraft();
              this.liveSaleForm.doc_number = '';
              this.liveSaleForm.client_name = '';
              this.liveSaleForm.amount_original = '';
              this.liveSaleForm.exchange_rate = '';
              this.liveSaleForm.seller_code = '';
              this.liveSaleForm.seller_name = '';
              this.liveSaleForm.reference_number = '';
              this.liveSaleForm.pos_terminal = '';
              this.liveSaleForm.pos_lot_number = '';
              this.liveSaleForm.original_sale_date = '';
              this.liveSaleForm.description = '';
              this.liveSaleForm.is_credit = false;
              this.liveSaleForm.initial_downpayment_amount = 0;
              this.liveSaleForm.initial_downpayment_account_id = null;
              this.liveSaleForm.tax_retention_amount = 0;
              this.liveSaleForm.tax_retention_proof = '';
              this.hasRetention = false;
              this.isMixedSale = false;
              this.mixedSalePayments = [];
              try {
                await this.loadInitialData();
              } catch (refreshErr) {
                console.warn('[TEV] Advertencia en refresco post-venta:', refreshErr);
              }
            } else {
              const errMsg = Array.isArray(d?.detail)
                ? d.detail.map(e => `${(e.loc || []).slice(-1)[0] || 'campo'}: ${e.msg}`).join(' | ')
                : ((d && d.detail) ? String(d.detail) : 'Ocurrió un error en la validación.');
              this.showToast('error', 'No se pudo registrar', errMsg);
            }
          } catch (e) {
            this.showToast('error', 'Error al procesar', e.message || 'Verifique la conexión con el servidor.');
          } finally {
            this.isSubmittingSale = false;
          }
        },

        async loadLiveMonitor() {
          try {
            const token = this.getToken();
            const res = await fetch(`/api/sales/live-monitor?date=${this.cuadreDate}`, {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.liveMonitorData = await res.json();
            }
          } catch (e) {
            console.error('Error loading live monitor:', e);
          }
        },

};
