// Modulo TEV: TEVCatalogEntities (Partidas Presupuestarias, Cajas/Bancos, Proveedores e Importacion)
window.TEVCatalogEntities = {
        openEditCategory(cat) {
          this.editingCat = { ...cat };
          this.showEditCatModal = true;
        },

        async saveEditedCategory() {
          const token = this.getToken();
          try {
            const res = await fetch('/api/categories/' + this.editingCat.id, {
              method: 'PUT',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify({
                monthly_budget_usd: this.editingCat.monthly_budget_usd,
                is_active: this.editingCat.is_active
              })
            });
            if (res.ok) {
              this.showEditCatModal = false;
              this.showToast('success', 'Partida Actualizada', 'Los cambios en la partida fueron guardados exitosamente.');
              await this.loadCategories();
            } else {
              const errData = await res.json();
              throw new Error(errData.detail || 'Error al guardar');
            }
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        async toggleCategoryActive(cat) {
          const confirmMsg = cat.is_active 
            ? `¿Desea inactivar la partida "${cat.code} - ${cat.name}"?\n\nLos registros históricos se conservarán intactos, pero no estará disponible para nuevos gastos.`
            : `¿Desea reactivar la partida "${cat.code} - ${cat.name}" para permitir nuevos registros de gastos?`;
            
          if (!confirm(confirmMsg)) return;

          const token = this.getToken();
          try {
            const res = await fetch('/api/categories/' + cat.id, {
              method: 'PUT',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify({
                is_active: !cat.is_active
              })
            });
            if (res.ok) {
              this.showToast('success', cat.is_active ? 'Partida Inactivada' : 'Partida Reactivada', 
                cat.is_active ? 'La partida fue retirada de nuevos registros.' : 'La partida está disponible nuevamente.');
              await this.loadCategories();
            } else {
              const errData = await res.json();
              throw new Error(errData.detail || 'Error al actualizar estado');
            }
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        openNewCategoryModal() {
          const maxCode = this.categories.length > 0 ? Math.max(...this.categories.map(c => c.code || 0)) : 0;
          this.newCatForm = {
            code: maxCode + 1,
            name: '',
            monthly_budget_usd: 100
          };
          this.showNewCatModal = true;
        },

        async saveNewCategory() {
          if (!this.newCatForm.name || !this.newCatForm.name.trim()) {
            this.showToast('warning', 'Nombre Requerido', 'Debe escribir el nombre de la partida presupuestaria');
            return;
          }
          if (!this.newCatForm.code) {
            this.showToast('warning', 'Código Requerido', 'Debe ingresar un código numérico para la partida');
            return;
          }
          const token = this.getToken();
          try {
            const res = await fetch('/api/categories', {
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify({
                code: parseInt(this.newCatForm.code),
                name: this.newCatForm.name.trim(),
                monthly_budget_usd: parseFloat(this.newCatForm.monthly_budget_usd) || 0
              })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al crear la partida');

            this.showNewCatModal = false;
            this.showToast('success', 'Partida Creada', `Partida "${data.name}" creada exitosamente`);
            await this.loadCategories();
            if (this.form.movement_type === 'EGRESO' && this.form.subtype === 'GASTO_OPERATIVO') {
              this.form.category_id = data.id;
            }
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        triggerExcelUpload() {
          this.$refs.excelInput.click();
        },

        async uploadExcelFile(event) {
          const file = event.target.files[0];
          if (!file) return;

          const token = this.getToken();
          const formData = new FormData();
          formData.append('file', file);

          this.showToast('warning', 'Procesando Archivo', 'Importando gastos desde el archivo Excel...');

          try {
            const res = await fetch('/api/import/excel', {
              method: 'POST',
              headers: {
                'Authorization': 'Bearer ' + token
              },
              body: formData
            });

            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al importar archivo');

            this.showToast('success', 'Importación Exitosa', data.message);
            this.filterMonth = data.month;
            await this.loadTransactions();
            await this.loadCategories();
            await this.loadAccounts();
            if (this.currentUser?.role === 'administradora' || this.currentUser?.role === 'directivo') {
              await this.loadCashFlowAll();
            }
          } catch (err) {
            this.showToast('error', 'Error al Importar', err.message);
          } finally {
            event.target.value = '';
          }
        },

        async confirmClearTransactions() {
          if (!confirm('¿Está seguro de que desea VACIAR todos los movimientos para empezar la base de datos totalmente limpia desde cero? Podrá volver a cargar cualquier Excel cuando lo desee.')) {
            return;
          }
          const token = this.getToken();
          try {
            const res = await fetch('/api/admin/clear-transactions', {
              method: 'POST',
              headers: {
                'Authorization': 'Bearer ' + token
              }
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al limpiar');

            this.showToast('success', 'Base Limpia', data.message);
            await this.loadTransactions();
            await this.loadCategories();
            await this.loadAccounts();
            if (this.currentUser?.role === 'administradora' || this.currentUser?.role === 'directivo') {
              await this.loadCashFlowAll();
            }
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        openNewAccountModal() {
          this.newAccountForm = {
            name: '',
            currency: 'USD',
            account_type: 'EFECTIVO',
            initial_balance: 0.0
          };
          this.showNewAccountModal = true;
        },

        async saveNewAccount() {
          if (!this.newAccountForm.name || !this.newAccountForm.name.trim()) {
            this.showToast('warning', 'Nombre Requerido', 'Debe escribir el nombre de la caja o banco');
            return;
          }
          const token = this.getToken();
          try {
            const payload = {
              name: this.newAccountForm.name.trim(),
              currency: this.newAccountForm.currency || 'USD',
              account_type: this.newAccountForm.account_type || 'EFECTIVO',
              initial_balance: parseFloat(this.newAccountForm.initial_balance) || 0.0,
              only_income: false
            };
            const res = await fetch('/api/accounts', {
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify(payload)
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al crear la cuenta');

            this.showNewAccountModal = false;
            this.showToast('success', 'Caja Creada', `La cuenta "${data.name}" fue creada exitosamente`);
            await this.loadAccounts();
            await this.loadAllAccounts();
            if (this.form) {
              this.form.account_id = data.id;
              if (typeof this.onAccountChange === 'function') {
                try { this.onAccountChange(); } catch(e) {}
              }
            }
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        openEditAccountModal(acc) {
          if (!acc) return;
          this.editingAccount = {
            id: acc.id,
            name: acc.name || '',
            currency: acc.currency || 'USD',
            account_type: acc.account_type || 'EFECTIVO',
            initial_balance: acc.initial_balance !== undefined ? acc.initial_balance : 0.0,
            is_active: Boolean(acc.is_active)
          };
          this.showEditAccountModal = true;
        },

        async saveEditAccount() {
          if (!this.editingAccount || !this.editingAccount.id) return;
          const token = this.getToken();
          try {
            const payload = {
              name: this.editingAccount.name ? this.editingAccount.name.trim() : undefined,
              account_type: this.editingAccount.account_type || 'EFECTIVO',
              initial_balance: parseFloat(this.editingAccount.initial_balance) || 0.0,
              is_active: (this.editingAccount.is_active === true || this.editingAccount.is_active === 'true')
            };
            const res = await fetch('/api/accounts/' + this.editingAccount.id, {
              method: 'PUT',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify(payload)
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al actualizar');

            this.showEditAccountModal = false;
            this.showToast('success', 'Caja Actualizada', 'Los datos de la cuenta fueron guardados');
            await this.loadAccounts();
            await this.loadAllAccounts();
          } catch (err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        async toggleAccountStatus(acc) {
          if (!acc || !acc.id) return;
          const token = this.getToken();
          try {
            const res = await fetch(`/api/accounts/${acc.id}/toggle-status`, {
              method: 'POST',
              headers: { 'Authorization': 'Bearer ' + token }
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al cambiar estado');
            this.showToast('success', 'Estado Actualizado', data.message);
            await this.loadAccounts();
            await this.loadAllAccounts();
          } catch(err) {
            this.showToast('error', 'Error', err.message);
          }
        },

        async loadAllAccounts() {
          const token = this.getToken();
          try {
            const res = await fetch('/api/accounts?all=true', {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              const list = await res.json();
              this.allAccountsList = list;
              if (!this.accounts || this.accounts.length === 0) {
                this.accounts = list.filter(a => a.is_active);
              }
            }
          } catch(err) {
            console.error('Error cargando cuentas completas:', err);
          }
        },

        async loadSuppliers() {
          try {
            const token = this.getToken();
            const res = await fetch('/api/suppliers', {
              headers: { 'Authorization': 'Bearer ' + token }
            });
            if (res.ok) {
              this.suppliers = await res.json();
            }
          } catch(e) { console.error(e); }
        },

        onSupplierSelect() {
          const sup = this.suppliers.find(s => s.id === parseInt(this.selectedSupplierId));
          if (sup) {
            this.selectedSupplierObj = sup;
            this.form.beneficiary = (sup.rif ? sup.rif + ' - ' : '') + sup.name;
          } else {
            this.selectedSupplierObj = null;
          }
        },

        openSupplierModal() {
          this.newSupplierForm = { name: '', rif: '', phone: '', bank_details: '' };
          this.showSupplierModal = true;
        },

        async saveNewSupplier() {
          if (!this.newSupplierForm.name.trim()) {
            alert('El nombre o razón social del proveedor es obligatorio.');
            return;
          }
          const token = this.getToken();
          const res = await fetch('/api/suppliers', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token },
            body: JSON.stringify(this.newSupplierForm)
          });
          if (res.ok) {
            const created = await res.json();
            await this.loadSuppliers();
            this.selectedSupplierId = created.id;
            this.onSupplierSelect();
            this.showSupplierModal = false;
            this.showToast('success', 'Proveedor Registrado', `Proveedor '${created.name}' guardado exitosamente.`);
          } else {
            let errMsg = 'Error al registrar proveedor';
            try {
              const err = await res.json();
              errMsg = err.detail || errMsg;
            } catch (e) {
              errMsg = `Error (${res.status}): ${res.statusText}`;
            }
            this.showToast('error', 'Error Proveedor', errMsg);
          }
        },

        openEditSupplierModal(sup) {
          const target = sup || this.selectedSupplierObj;
          if (!target) {
            this.showToast('error', 'Proveedor Requerido', 'Seleccione un proveedor para editar.');
            return;
          }
          this.editingSupplier = {
            id: target.id,
            name: target.name || '',
            rif: target.rif || '',
            phone: target.phone || '',
            bank_details: target.bank_details || '',
            is_active: target.is_active !== false
          };
          this.showEditSupplierModal = true;
        },

        async saveEditSupplier() {
          if (!this.editingSupplier || !this.editingSupplier.id) return;
          if (!this.editingSupplier.name.trim()) {
            this.showToast('error', 'Nombre Requerido', 'La razón social del proveedor es obligatoria.');
            return;
          }
          this.isSavingSupplier = true;
          try {
            const token = this.getToken();
            const res = await fetch('/api/suppliers/' + this.editingSupplier.id, {
              method: 'PUT',
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token
              },
              body: JSON.stringify({
                name: this.editingSupplier.name.trim(),
                rif: this.editingSupplier.rif ? this.editingSupplier.rif.trim() : null,
                phone: this.editingSupplier.phone ? this.editingSupplier.phone.trim() : null,
                bank_details: this.editingSupplier.bank_details ? this.editingSupplier.bank_details.trim() : '',
                is_active: this.editingSupplier.is_active
              })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al actualizar proveedor');
            await this.loadSuppliers();
            if (this.selectedSupplierId === this.editingSupplier.id) {
              this.onSupplierSelect();
            }
            this.showEditSupplierModal = false;
            this.showToast('success', 'Proveedor Actualizado', `Datos del proveedor '${data.name}' actualizados correctamente.`);
          } catch (err) {
            this.showToast('error', 'Error Proveedor', err.message);
          } finally {
            this.isSavingSupplier = false;
          }
        },

        openSupplierDirectory() {
          this.supplierSearchQuery = '';
          this.showSupplierDirectoryModal = true;
        },

        getFilteredSuppliers() {
          if (!this.suppliers || !Array.isArray(this.suppliers)) return [];
          const q = (this.supplierSearchQuery || '').toLowerCase().trim();
          if (!q) return this.suppliers;
          return this.suppliers.filter(s =>
            (s.name && s.name.toLowerCase().includes(q)) ||
            (s.rif && s.rif.toLowerCase().includes(q)) ||
            (s.phone && s.phone.toLowerCase().includes(q)) ||
            (s.bank_details && s.bank_details.toLowerCase().includes(q))
          );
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
