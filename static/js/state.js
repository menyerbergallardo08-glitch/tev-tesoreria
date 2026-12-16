// Estado Inicial Reactivo TEV Tesoreria
window.TEVState = {
        currentUser: null,
        activeTab: 'registro',
        cashFlowSubTab: 'resumen',
        loading: false,
        loginError: '',
        loginForm: { username: '', password: '' },

        accounts: [],
        allAccountsList: [],
        categories: [],
        transactions: [],
        usersList: [],
        filterMonth: new Date().toISOString().slice(0, 7),
        salesFilterMode: 'mes',
        salesFilterDate: new Date().toISOString().split('T')[0],
        filterType: '',
        filterCategoryStatus: 'all',

        selectedAccountCurrency: 'USD',

        form: {
          date: new Date().toISOString().split('T')[0],
          movement_type: 'EGRESO',
          subtype: 'GASTO_OPERATIVO',
          account_id: 1,
          category_id: '',
          amount_original: '',
          currency: 'USD',
          exchange_rate: '',
          exchange_rate: '',
          exchange_rate: 756.71,
          amount_usd: 0,
          reference_number: '',
          invoice_date: '',
          beneficiary: '',
          description: '',
          tax_retention_amount: 0,
          tax_retention_proof: ''
        },

        retentionAssistant: {
          active: false,
          currency: 'USD',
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
        },

        discountAssistant: {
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
        },

        expenseLastAmountSource: 'original',
        isMultiPaymentExpense: false,
        multiPaymentCurrency: 'USD',
        multiPaymentTotalUsd: '',
        multiPaymentTotalVes: '',
        multiPaymentRate: '',
        expensePayments: [],

        cashFlowData: {
          initial_balance_usd: 0,
          total_inflows_usd: 0,
          total_outflows_usd: 0,
          fx_differential_usd: 0,
          net_cash_flow_usd: 0,
          tax_retentions_accumulated_usd: 0,
          fiscal_reserve_seniat_usd: 0,
          free_operational_cash_usd: 0,
          final_balance_usd: 0,
          accounts_detail: [],
          inflows_breakdown: {},
          outflows_breakdown: {}
        },

        annualCashFlow: { year: 2026, months: [] },
        dailyCashFlow: [],
        dailyCashFlowTotals: {},
        dailyViewMode: 'matriz',
        cashFlowViewMode: 'with_fx',
        directorKpis: null,
        loadingDirectorKpis: false,

        activeTab: 'pos_caliente',
        
        paymentMethod: 'EFECTIVO_USD',
        digitalChannel: 'CASHEA',
        hasRetention: false,
        hasCasheaDownpayment: false,
        isMixedSale: false,
        mixedSalePayments: [],
        isSubmittingSale: false,
        isSubmittingMovement: false,
        loadingBcv: false,

        // Modal y Formulario de Corrección de Movimientos
        showEditTransactionModal: false,
        editingTx: null,
        editingTxForm: {
          date: '',
          invoice_date: '',
          subtype: '',
          beneficiary: '',
          client_rif: '',
          doc_type: 'FACTURA_FISCAL',
          doc_number: '',
          reference_number: '',
          description: '',
          amount_original: '',
          currency: 'USD',
          exchange_rate: '',
          account_id: '',
          category_id: '',
          tax_retention_amount: '',
          tax_retention_proof: '',
          edit_reason: ''
        },
        editingTxDiscount: {
          active: false,
          total_invoice: '',
          discount_type: 'percent',
          discount_value: '',
          discount_amount: 0,
          net_to_pay: 0
        },
        isSavingEditTx: false,

        setDocumentType(type) {
          if (type === 'CASHEA') {
            this.liveSaleForm.doc_type = 'FACTURA_FISCAL';
            this.setPaymentMethod('CASHEA');
          } else if (type === 'DEVOLUCION' || type === 'NOTA_CREDITO') {
            this.liveSaleForm.doc_type = 'NOTA_CREDITO';
            this.paymentMethod = 'NOTA_CREDITO';
          } else {
            this.liveSaleForm.doc_type = type;
            if (this.paymentMethod === 'CASHEA') {
              this.setPaymentMethod('EFECTIVO_USD');
            }
          }
        },

        setPaymentMethod(method) {
          this.isMixedSale = false;
          this.paymentMethod = method;
          if (method === 'EFECTIVO_USD') {
            const acc = this.accounts.find(a => a.name.includes('Efectivo USD') && a.currency === 'USD') || this.accounts.find(a => a.currency === 'USD');
            if (acc) this.liveSaleForm.account_id = acc.id;
            this.liveSaleForm.currency = 'USD';
            this.liveSaleForm.pos_terminal = '';
            this.liveSaleForm.pos_lot_number = '';
          } else if (method === 'EFECTIVO_VES') {
            const acc = this.accounts.find(a => a.name.includes('Efectivo VES') && a.currency === 'VES') || this.accounts.find(a => a.currency === 'VES');
            if (acc) this.liveSaleForm.account_id = acc.id;
            this.liveSaleForm.currency = 'VES';
            this.liveSaleForm.pos_terminal = '';
            this.liveSaleForm.pos_lot_number = '';
          } else if (method === 'POS') {
            this.liveSaleForm.currency = 'VES';
            if (!this.liveSaleForm.pos_terminal) this.liveSaleForm.pos_terminal = 'POS Banesco';
            this.onPosTerminalChange();
          } else if (method === 'PAGO_MOVIL') {
            this.liveSaleForm.currency = 'VES';
            const currentAcc = this.accounts.find(a => a.id === this.liveSaleForm.account_id);
            if (!currentAcc || currentAcc.currency !== 'VES' || currentAcc.account_type !== 'BANCO') {
              const acc = this.accounts.find(a => a.is_active && a.currency === 'VES' && a.account_type === 'BANCO') ||
                          this.accounts.find(a => a.is_active && a.name.includes('Banesco')) ||
                          this.accounts.find(a => a.currency === 'VES');
              if (acc) this.liveSaleForm.account_id = acc.id;
            }
            this.liveSaleForm.pos_terminal = '';
            this.liveSaleForm.pos_lot_number = '';
          } else if (method === 'ZELLE') {
            this.liveSaleForm.currency = 'USD';
            const acc = this.accounts.find(a => a.is_active && (a.name.toUpperCase().includes('ZELLE') || a.name.toUpperCase().includes('PANAM'))) ||
                        this.accounts.find(a => a.is_active && a.currency === 'USD' && a.account_type === 'BANCO') ||
                        this.accounts.find(a => a.currency === 'USD');
            if (acc) this.liveSaleForm.account_id = acc.id;
            this.liveSaleForm.pos_terminal = '';
            this.liveSaleForm.pos_lot_number = '';
          } else if (method === 'USDT') {
            this.liveSaleForm.currency = 'USD';
            const acc = this.accounts.find(a => a.is_active && (a.currency === 'USDT' || a.name.toUpperCase().includes('BINANCE') || a.name.toUpperCase().includes('USDT'))) ||
                        this.accounts.find(a => a.currency === 'USD');
            if (acc) this.liveSaleForm.account_id = acc.id;
            this.liveSaleForm.pos_terminal = '';
            this.liveSaleForm.pos_lot_number = '';
          } else if (method === 'CASHEA') {
            this.liveSaleForm.currency = 'USD';
            const acc = this.accounts.find(a => a.name.includes('Cashea')) || this.accounts.find(a => a.name.includes('BNC')) || (this.accounts.length > 0 ? this.accounts[0] : null);
            if (acc) this.liveSaleForm.account_id = acc.id;
            this.liveSaleForm.pos_terminal = '';
            this.liveSaleForm.pos_lot_number = '';
          } else if (method === 'NOTA_CREDITO') {
            const acc = this.accounts.find(a => a.name.includes('Nota') || a.name.includes('Saldo')) || (this.accounts.length > 0 ? this.accounts[0] : null);
            if (acc) this.liveSaleForm.account_id = acc.id;
            this.liveSaleForm.is_credit = false;
            this.liveSaleForm.pos_terminal = '';
            this.liveSaleForm.pos_lot_number = '';
          } else if (method === 'DIGITAL') {
            this.onDigitalChannelChange();
          }
        },

        onPosTerminalChange() {
          const t = this.liveSaleForm.pos_terminal || 'POS Banesco';
          let match = null;
          if (t.includes('Banesco')) match = this.accounts.find(a => a.name.includes('Banesco'));
          else if (t.includes('Bancaribe')) match = this.accounts.find(a => a.name.includes('Bancaribe'));
          else if (t.includes('Venezuela')) match = this.accounts.find(a => a.name.includes('Venezuela'));
          else if (t.includes('BNC')) match = this.accounts.find(a => a.name.includes('BNC'));
          
          if (match) this.liveSaleForm.account_id = match.id;
          else if (this.accounts.length > 0) this.liveSaleForm.account_id = this.accounts[0].id;
        },

        onDigitalChannelChange() {
          let match = null;
          if (this.digitalChannel === 'CASHEA') match = this.accounts.find(a => a.name.includes('Cashea'));
          else if (this.digitalChannel === 'ZELLE') match = this.accounts.find(a => a.name.includes('Zelle'));
          else if (this.digitalChannel === 'BINANCE') match = this.accounts.find(a => a.name.includes('Binance') || a.currency === 'USDT');
          
          if (match) this.liveSaleForm.account_id = match.id;
        },

        getSelectedAccountNameForLive() {
          const acc = this.accounts.find(a => a.id === this.liveSaleForm.account_id);
          return acc ? `${acc.name} (${acc.currency})` : 'Caja Principal';
        },

        liveSaleForm: {
          date: new Date().toISOString().split('T')[0],
          doc_type: 'FACTURA_FISCAL',
          doc_number: '',
          client_name: '',
          client_rif: '',
          seller_code: '',
          seller_name: '',
          is_credit: false,
          amount_original: '',
          currency: 'USD',
          exchange_rate: '',
          account_id: 1,
          pos_terminal: '',
          pos_lot_number: '',
          tax_retention_amount: 0,
          tax_retention_proof: '',
          reference_number: '',
          description: ''
        },
        liveMonitorData: null,
        receivablesList: [],
        cxcSearch: '',
        cxcStatusFilter: '',
        cxcChannelFilter: 'TODOS',
        cxcKpis: {
          total_pending_usd: 0,
          total_clientes_pending_usd: 0,
          total_cashea_pending_usd: 0
        },
        lastCreatedHistoricalId: null,
        showAbonoModal: false,
        selectedCreditObj: null,
        abonoForm: {
          date: new Date().toISOString().split('T')[0],
          amount_original: '',
          currency: 'USD',
          exchange_rate: '',
          account_id: 1,
          seller_code: '',
          seller_name: '',
          reference_number: '',
          description: '',
          is_retention: false,
          tax_retention_proof: ''
        },
        commissionsData: null,
        commissionsFilterMode: 'semana', // 'dia' | 'semana' | 'rango' | 'mes'
        commissionsDate: new Date().toISOString().split('T')[0],
        commissionsWeekStart: (() => {
          const d = new Date();
          const day = d.getDay();
          const diff = d.getDate() - day + (day === 0 ? -6 : 1);
          const mon = new Date(d.getFullYear(), d.getMonth(), diff);
          return mon.toISOString().split('T')[0];
        })(),
        commissionsWeekEnd: (() => {
          const d = new Date();
          const day = d.getDay();
          const diff = d.getDate() - day + (day === 0 ? -6 : 1);
          const sun = new Date(d.getFullYear(), d.getMonth(), diff + 6);
          return sun.toISOString().split('T')[0];
        })(),
        commissionsDateFrom: new Date(new Date().getFullYear(), new Date().getMonth(), 1).toISOString().split('T')[0],
        commissionsDateTo: new Date().toISOString().split('T')[0],
        commissionsMonth: new Date().toISOString().slice(0, 7),
        commissionsSubTab: 'liquidacion',
        isLoadingCommissions: false,
        cuadreDate: new Date().toISOString().split('T')[0],
        cashCloseSummary: null,
        cashCloseHistory: [],
        salesAccumulatedData: null,
        showCashCloseReceiptModal: false,
        cuadreNotes: '',
        cuadreAuditFilter: 'ALL',
        cuadreAuditSearch: '',

        arqueo: {
          b100: 0, b50: 0, b20: 0, b10: 0, b5: 0, b1: 0
        },
        arqueoVES: {
          b500: 0, b200: 0, b100: 0, b50: 0, b20: 0, b10: 0
        },
        arqueoCurrency: 'USD',
        showArqueoVesReceiptModal: false,
        duplicateWarning: false,
        duplicateWarningMessage: '',

        bcvRate: parseFloat(localStorage.getItem('tev_bcv_rate')) || 881.88,
        newBcvRate: parseFloat(localStorage.getItem('tev_bcv_rate')) || 881.88,
        showBcvRateModal: false,
        suppliers: [],
        selectedSupplierId: '',
        selectedSupplierObj: null,
        showSupplierModal: false,
        showEditSupplierModal: false,
        showSupplierDirectoryModal: false,
        supplierSearchQuery: '',
        isSavingSupplier: false,
        newSupplierForm: { name: '', rif: '', phone: '', bank_details: '' },
        editingSupplier: { id: null, name: '', rif: '', phone: '', bank_details: '', is_active: true },
        filterDate: new Date().toISOString().split('T')[0],
        movFilterMode: 'mes',
        movFilterMonth: new Date().toISOString().slice(0, 7),
        movDateFrom: new Date(new Date().getFullYear(), new Date().getMonth(), 1).toISOString().split('T')[0],
        movDateTo: new Date().toISOString().split('T')[0],
        movFilterSubtype: '',
        movSelectedCategoryIds: [],
        movSelectedSuppliers: [],
        movShowCatDropdown: false,
        movShowSupDropdown: false,
        movSupplierFilterSearch: '',
        budgetDetailCategory: null,
        budgetDetailItems: [],
        isLoadingBudgetDetail: false,
        outflowsSummary: {
          period_label: '',
          gastos_operativos_usd: 0,
          gastos_operativos_count: 0,
          pagos_proveedores_usd: 0,
          pagos_proveedores_count: 0,
          otros_egresos_usd: 0,
          otros_egresos_count: 0,
          total_egresos_usd: 0,
          total_egresos_count: 0
        },
        showArqueoReceiptModal: false,
        onePageMode: 'mensual',
        onePageDate: new Date().toISOString().split('T')[0],
        dailyOnePageData: null,

        showConfirmModal: false,
        showHistoricalDebtModal: false,
        historicalDebtForm: {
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
          collect_account_id: '',
          collect_amount_original: '',
          collect_currency: 'USD',
          collect_exchange_rate: '',
          collect_reference: ''
        },
        showConvertInvoiceModal: false,
        selectedConvertNoteObj: null,
        convertInvoiceForm: {
          new_doc_number: '',
          invoice_date: new Date().toISOString().split('T')[0],
          new_total_usd: '',
          notes: '',
          has_retention: false,
          retention_amount_original: '',
          retention_currency: 'VES',
          retention_exchange_rate: '',
          retention_proof: '',
          collect_now: false,
          collect_date: new Date().toISOString().split('T')[0],
          collect_account_id: '',
          collect_amount_original: '',
          collect_currency: 'USD',
          collect_exchange_rate: '',
          collect_reference: ''
        },
        showTransferModal: false,
        showEditCatModal: false,
        showNewCatModal: false,
        showNewAccountModal: false,
        showEditAccountModal: false,
        showInitialBalancesModal: false,
        showChangePasswordModal: false,
        showNewUserModal: false,
        showEditUserModal: false,
        showResetPasswordModal: false,
        showOnePageModal: false,
        showAuditDetailModal: false,
        auditLogs: [],
        auditFilterAction: '',
        auditFilterUser: '',
        selectedAuditDetail: null,
        companyRif: 'J-50248654-2',

        editingCat: {},
        newCatForm: { code: null, name: '', monthly_budget_usd: 0 },
        editingAccount: {},
        newAccountForm: { name: '', currency: 'USD', account_type: 'EFECTIVO', initial_balance: 0 },
        selectedUserForReset: null,

        changePasswordForm: { old_password: '', new_password: '' },
        newUserForm: { full_name: '', username: '', role: 'cajera', password: '' },
        editUserForm: { id: null, full_name: '', username: '', role: 'cajera', password: '' },
        resetPasswordForm: { new_password: '' },
        monthlyBalancesForm: [],

        transferForm: {
          date: new Date().toISOString().split('T')[0],
          origin_account_id: 3, // Banco Banesco VES
          destination_account_id: 1, // Efectivo USD
          amount_origin: '',
          amount_destination: '',
          exchange_rate: 756.71,
          reference_number: '',
          description: ''
        },

        showManualsModal: false,
        showManualReaderModal: false,
        currentManual: { role: '', title: '', content: '' },

        openManualsModal() {
          this.showManualsModal = true;
        },

        async openManualReader(role) {
          try {
            const token = this.getToken();
            const res = await fetch(`/api/manuals/${role}`, {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              const data = await res.json();
              const roleTitles = {
                'cajera': '👩‍💼 Manual Operativo: Cajera (Punto de Venta y Arqueo)',
                'administradora': '👩‍💻 Manual de Gestión: Administradora (Tesorería Central)',
                'directivo': '👔 Manual Estratégico: Directivo (Gerencia y Finanzas)'
              };
              this.currentManual = {
                role: role,
                title: roleTitles[role] || 'Manual de Usuario',
                content: data.content
              };
              this.showManualReaderModal = true;
            } else {
              this.showToast('error', 'Error al cargar', 'No se pudo cargar el manual seleccionado.');
            }
          } catch (e) {
            this.showToast('error', 'Error de Conexión', 'Verifique su conexión con el servidor.');
          }
        },

        printManual() {
          window.print();
        },

        async downloadManual(role) {
          if (!role) return;
          try {
            const token = this.getToken();
            const res = await fetch(`/api/manuals/${role}/download`, {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (!res.ok) {
              const err = await res.json().catch(() => ({}));
              this.showToast('error', 'Descarga denegada', err.detail || 'No tiene permisos para descargar este manual.');
              return;
            }
            const blob = await res.blob();
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `MANUAL_${String(role).toUpperCase()}.md`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            window.URL.revokeObjectURL(url);
          } catch (e) {
            this.showToast('error', 'Error de Conexión', 'No se pudo descargar el manual.');
          }
        },

        toast: { show: false, type: 'success', title: '', message: '' },

        showToast(type, title, message) {
          this.toast = { show: true, type, title, message };
          setTimeout(() => { this.toast.show = false; }, 4000);
        },

        getToken() {
          return sessionStorage.getItem('tev_token');
        },

        async quickLogin(user, pass) {
          this.loginForm.username = user;
          this.loginForm.password = pass;
          await this.handleLogin();
        },

};
