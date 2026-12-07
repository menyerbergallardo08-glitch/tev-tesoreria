// Modulo TEV: TEVUsersAudit (Saldos Iniciales, Gestion de Usuarios, Auditoria y KPIs Directivos)
window.TEVUsersAudit = {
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
            const res = await fetch('/api/auth/users/purge-test-users', {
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
            let url = '/api/audit/logs?limit=150';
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
};
