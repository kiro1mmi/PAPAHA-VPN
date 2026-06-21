/**
 * UI Manager для управления интерфейсом
 */
class UIManager {
    constructor() {
        this.elements = {
            balance: document.getElementById('balance'),
            mainKey: document.getElementById('main-key'),
            copyMainKey: document.getElementById('copy-main-key'),
            devicesList: document.getElementById('devices-list'),
            tariffsList: document.getElementById('tariffs-list')
        };
    }

    renderUserInfo(userData) {
        // Отображение баланса
        const balance = userData.user.balance || 0;
        this.elements.balance.textContent = `${balance.toFixed(2)}₽`;

        // Отображение главного ключа
        if (userData.access_key) {
            this.elements.mainKey.innerHTML = `<div class="key-text">${userData.access_key}</div>`;
            this.elements.copyMainKey.style.display = 'block';
        } else {
            this.elements.mainKey.innerHTML = '<div class="key-loading">Ключ недоступен</div>';
        }
    }

    renderDevices(devices) {
        if (!devices || devices.length === 0) {
            this.elements.devicesList.innerHTML = '<div class="no-devices">Нет дополнительных устройств</div>';
            return;
        }

        this.elements.devicesList.innerHTML = devices.map(device => `
            <div class="device-item" data-device-id="${device.id}">
                <div class="device-item-header">
                    <div class="device-header">
                        <span class="device-icon">📱</span>
                        <span class="device-name">${this.escapeHtml(device.device_name)}</span>
                    </div>
                    <button class="btn-delete" onclick="window.deleteDevice(${device.id})">Удалить</button>
                </div>
                <div class="device-key">
                    ${device.access_key || 'Ключ недоступен'}
                </div>
                <button class="btn-copy" onclick="window.copyKey('${device.access_key}', this)">
                    Копировать ключ
                </button>
            </div>
        `).join('');
    }

    renderTariffs(tariffs) {
        this.elements.tariffsList.innerHTML = tariffs.map(tariff => `
            <div class="tariff-card" onclick="window.selectTariff('${tariff.name}', ${tariff.amount})">
                <div class="tariff-header">
                    <div class="tariff-name">${tariff.name}</div>
                    <div class="tariff-amount">${tariff.amount.toFixed(0)}₽</div>
                </div>
                <div class="tariff-description">${tariff.description}</div>
            </div>
        `).join('');
    }

    showLoading(element) {
        if (element) {
            element.innerHTML = '<div class="loading">Загрузка...</div>';
        }
    }

    showError(message) {
        if (window.Telegram && window.Telegram.WebApp) {
            window.Telegram.WebApp.showAlert(message);
        } else {
            alert(message);
        }
    }

    showSuccess(message) {
        if (window.Telegram && window.Telegram.WebApp) {
            window.Telegram.WebApp.showAlert(message);
        } else {
            alert(message);
        }
    }

    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }
}
