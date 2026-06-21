/**
 * API клиент для взаимодействия с сервером
 */
class APIClient {
    constructor(baseURL) {
        this.baseURL = baseURL || '';
    }

    async getUser(telegramId, username, firstName) {
        const url = `${this.baseURL}/api/user/${telegramId}?username=${encodeURIComponent(username)}&first_name=${encodeURIComponent(firstName)}`;
        const response = await fetch(url);
        if (!response.ok) {
            throw new Error('Failed to get user');
        }
        return await response.json();
    }

    async createDevice(telegramId, deviceName) {
        const response = await fetch(`${this.baseURL}/api/device`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                telegram_id: telegramId,
                device_name: deviceName
            })
        });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Failed to create device');
        }
        
        return await response.json();
    }

    async deleteDevice(deviceId) {
        const response = await fetch(`${this.baseURL}/api/device/${deviceId}`, {
            method: 'DELETE'
        });
        
        if (!response.ok) {
            throw new Error('Failed to delete device');
        }
        
        return await response.json();
    }

    async getTariffs() {
        const response = await fetch(`${this.baseURL}/api/tariffs`);
        if (!response.ok) {
            throw new Error('Failed to get tariffs');
        }
        return await response.json();
    }
}
