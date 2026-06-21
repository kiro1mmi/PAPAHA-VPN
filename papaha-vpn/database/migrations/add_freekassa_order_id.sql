-- Добавление поля freekassa_order_id для хранения уникального ID заказа Free Kassa
ALTER TABLE payments ADD COLUMN freekassa_order_id TEXT;

-- Создание уникального индекса для предотвращения дублей
CREATE UNIQUE INDEX IF NOT EXISTS idx_fk_order_id 
ON payments(freekassa_order_id) 
WHERE freekassa_order_id IS NOT NULL;
