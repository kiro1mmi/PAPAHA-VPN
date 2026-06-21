/**
 * Утилиты
 */

/**
 * Копирование текста в буфер обмена
 */
function copyToClipboard(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
        return navigator.clipboard.writeText(text);
    } else {
        // Fallback для старых браузеров
        const textarea = document.createElement('textarea');
        textarea.value = text;
        textarea.style.position = 'fixed';
        textarea.style.opacity = '0';
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand('copy');
        document.body.removeChild(textarea);
        return Promise.resolve();
    }
}

/**
 * Haptic Feedback через Telegram Web App API
 */
function triggerHapticFeedback(type = 'medium') {
    if (window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.HapticFeedback) {
        if (type === 'light') {
            window.Telegram.WebApp.HapticFeedback.impactOccurred('light');
        } else if (type === 'medium') {
            window.Telegram.WebApp.HapticFeedback.impactOccurred('medium');
        } else if (type === 'heavy') {
            window.Telegram.WebApp.HapticFeedback.impactOccurred('heavy');
        } else if (type === 'success') {
            window.Telegram.WebApp.HapticFeedback.notificationOccurred('success');
        } else if (type === 'error') {
            window.Telegram.WebApp.HapticFeedback.notificationOccurred('error');
        }
    }
}

/**
 * Кэширование данных в localStorage
 */
function cacheData(key, data) {
    try {
        localStorage.setItem(key, JSON.stringify(data));
    } catch (e) {
        console.error('Failed to cache data:', e);
    }
}

/**
 * Получение кэшированных данных
 */
function getCachedData(key) {
    try {
        const data = localStorage.getItem(key);
        return data ? JSON.parse(data) : null;
    } catch (e) {
        console.error('Failed to get cached data:', e);
        return null;
    }
}

/**
 * Очистка кэша
 */
function clearCache() {
    try {
        localStorage.clear();
    } catch (e) {
        console.error('Failed to clear cache:', e);
    }
}
