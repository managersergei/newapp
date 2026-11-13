// Проверка подписи Telegram initData.
// Схема: secret = HMAC_SHA256(key="WebAppData", msg=botToken);
//        hash   = HMAC_SHA256(key=secret, msg=dataCheckString).
// dataCheckString — пары key=value (кроме hash), сортировка по ключу, через \n.
import crypto from 'node:crypto';

export function verifyInitData(initData, botToken) {
  if (!initData || !botToken) return null;
  const params = new URLSearchParams(initData);
  const hash = params.get('hash');
  if (!hash) return null;
  params.delete('hash');

  const dcs = [...params.entries()]
    .map(([k, v]) => `${k}=${v}`)
    .sort()
    .join('\n');

  const secret = crypto.createHmac('sha256', 'WebAppData').update(botToken).digest();
  const calc = crypto.createHmac('sha256', secret).update(dcs).digest('hex');
  if (calc !== hash) return null;

  const userRaw = params.get('user');
  if (!userRaw) return null;
  try {
    const user = JSON.parse(userRaw);
    return { id: String(user.id), username: user.username || null, firstName: user.first_name || null };
  } catch {
    return null;
  }
}
