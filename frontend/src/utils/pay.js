/**
 * 用后端返回的 payForm 组装隐藏表单并提交到快跑云收银台。
 *
 * 支付参数（含 sign / timestamp / sign_type=RSA）由后端用商户私钥加签，
 * 前端只负责原样提交，不得改写任何字段，也不走 axios（表单跨域跳转）。
 * 下单页与订单列表的「继续支付」共用此函数，避免两处表单逻辑分叉。
 */
export function submitPayForm(payForm) {
  if (!payForm?.action || !payForm?.fields) {
    throw new Error('支付参数返回异常，请稍后重试')
  }

  const form = document.createElement('form')
  form.method = payForm.method || 'POST'
  form.action = payForm.action
  form.target = '_self'
  form.style.display = 'none'

  Object.entries(payForm.fields).forEach(([key, value]) => {
    const input = document.createElement('input')
    input.type = 'hidden'
    input.name = key
    input.value = value == null ? '' : String(value)
    form.appendChild(input)
  })

  document.body.appendChild(form)
  form.submit()
}
