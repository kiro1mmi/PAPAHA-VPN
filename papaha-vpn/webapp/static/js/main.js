/**
 * Главный файл приложения
 */

// Инициализация
const api = new APIClient();
const ui = new UIManager();

let currentUser = null;
let telegramUser = null;

// Инициализация Telegram Web App
if (window.Telegram && window.Telegram.WebApp) {
    const tg = window.Telegram.WebApp;
    tg.ready();
    tg.expand();
    
    telegramUser = tg.initDataUnsafe.user;
    
    if (!telegramUser) {
        ui.showError('Ошибка: не удалось получить данные пользователя Telegram');
    }
} else {
    // Для тестирования вне Telegram
    telegramUser = {
        id: 123456789,
        username: 'testuser',
        first_name: 'Test'
    };
}

// Загрузка данных пользователя
async function loadUserData() {
    try {
        const userData = await api.getUser(
            telegramUser.id,
            telegramUser.username || '',
            telegramUser.first_name || 'User'
        );
        
        currentUser = userData;
        
        // Отображение данных
        ui.renderUserInfo(userData);
        ui.renderDevices(userData.devices);
        
        // Кэширование
        cacheData('user_data', userData);
        
    } catch (error) {
        console.error('Error loading user data:', error);
        ui.showError('Ошибка загрузки данных');
        
        // Попытка загрузить из кэша
        const cachedData = getCachedData('user_data');
        if (cachedData) {
            currentUser = cachedData;
            ui.renderUserInfo(cachedData);
            ui.renderDevices(cachedData.devices);
        }
    }
}

// Загрузка тарифов
async function loadTariffs() {
    try {
        const tariffs = await api.getTariffs();
        ui.renderTariffs(tariffs);
    } catch (error) {
        console.error('Error loading tariffs:', error);
    }
}

// Копирование ключа
window.copyKey = async function(key, button) {
    try {
        await copyToClipboard(key);
        triggerHapticFeedback('success');
        
        // Визуальная обратная связь
        const originalText = button.textContent;
        button.textContent = '✓ Скопировано';
        button.classList.add('copied');
        
        setTimeout(() => {
            button.textContent = originalText;
            button.classList.remove('copied');
        }, 2000);
        
    } catch (error) {
        console.error('Error copying key:', error);
        triggerHapticFeedback('error');
        ui.showError('Ошибка копирования');
    }
};

// Копирование главного ключа
document.getElementById('copy-main-key').addEventListener('click', function() {
    if (currentUser && currentUser.access_key) {
        window.copyKey(currentUser.access_key, this);
    }
});

// Добавление устройства
document.getElementById('add-device').addEventListener('click', function() {
    triggerHapticFeedback('light');
    document.getElementById('add-device-modal').style.display = 'flex';
    document.getElementById('device-name-input').value = '';
    document.getElementById('device-name-input').focus();
});

// Отмена добавления устройства
document.getElementById('cancel-add-device').addEventListener('click', function() {
    triggerHapticFeedback('light');
    document.getElementById('add-device-modal').style.display = 'none';
});

// Подтверждение добавления устройства
document.getElementById('confirm-add-device').addEventListener('click', async function() {
    const deviceName = document.getElementById('device-name-input').value.trim();
    
    if (!deviceName) {
        ui.showError('Введите название устройства');
        return;
    }
    
    try {
        triggerHapticFeedback('medium');
        document.getElementById('add-device-modal').style.display = 'none';
        
        ui.showLoading(ui.elements.devicesList);
        
        const newDevice = await api.createDevice(telegramUser.id, deviceName);
        
        triggerHapticFeedback('success');
        
        // Перезагрузка данных
        await loadUserData();
        
    } catch (error) {
        console.error('Error creating device:', error);
        triggerHapticFeedback('error');
        ui.showError(error.message || 'Ошибка создания устройства');
        
        // Перезагрузка данных для восстановления списка
        await loadUserData();
    }
});

// Удаление устройства
window.deleteDevice = async function(deviceId) {
    if (!confirm('Удалить это устройство?')) {
        return;
    }
    
    try {
        triggerHapticFeedback('medium');
        
        ui.showLoading(ui.elements.devicesList);
        
        await api.deleteDevice(deviceId);
        
        triggerHapticFeedback('success');
        
        // Перезагрузка данных
        await loadUserData();
        
    } catch (error) {
        console.error('Error deleting device:', error);
        triggerHapticFeedback('error');
        ui.showError('Ошибка удаления устройства');
        
        // Перезагрузка данных для восстановления списка
        await loadUserData();
    }
};

// Выбор тарифа
window.selectTariff = function(tariffName, amount) {
    triggerHapticFeedback('medium');
    
    // Отправка сообщения боту для создания платежа
    if (window.Telegram && window.Telegram.WebApp) {
        window.Telegram.WebApp.sendData(JSON.stringify({
            action: 'payment',
            tariff: tariffName,
            amount: amount
        }));
    } else {
        ui.showError('Функция доступна только в Telegram');
    }
};

// Инициализация при загрузке
document.addEventListener('DOMContentLoaded', async function() {
    await loadUserData();
    await loadTariffs();
});
