import { createContext, useContext, useEffect, useMemo, useState } from 'react'

const S = {
  en: {
    shop: 'Shop', orders: 'My orders', support: 'Returns & support', account: 'Account', signIn: 'Sign in', signOut: 'Sign out',
    search: 'Search clothes, shoes, home…', cart: 'Cart', notifications: 'Notifications', askNova: 'Ask Nova', admin: 'Admin',
    addToCart: 'Add to cart', added: 'Added to cart', outOfStock: 'Out of stock', size: 'Size', color: 'Colour', qty: 'Quantity',
    checkout: 'Checkout', subtotal: 'Subtotal', discount: 'Discount', shipping: 'Shipping', total: 'Total', free: 'Free',
    placeOrder: 'Place order', continueShopping: 'Continue shopping', emptyCart: 'Your cart is empty', reviews: 'Reviews',
    sortBy: 'Sort by', filters: 'Filters', results: 'results', loadMore: 'Show more', price: 'Price', category: 'Category',
    all: 'All', onSale: 'On sale', estimated: 'Estimated', confirmedSlot: 'Confirmed slot', track: 'Track',
    assistantTitle: 'Nova, your shopping assistant', assistantHint: 'Ask about products, sizes, delivery or your orders',
    send: 'Send', newChat: 'New chat', typeMessage: 'Message Nova…', thinking: 'Thinking',
    confirm: 'Confirm', cancel: 'Cancel', save: 'Save', language: 'Language', profile: 'Profile',
    status: {
      order_confirmed: 'Order confirmed', confirmed: 'Confirmed', processing: 'Processing', packed: 'Packed', shipped: 'Shipped',
      in_transit: 'In transit', at_local_distribution_center: 'At local distribution center', out_for_delivery: 'Out for delivery',
      delivered: 'Delivered', delivery_failed: 'Delivery failed', returned: 'Returned', cancelled: 'Cancelled',
    },
  },
  fr: {
    shop: 'Boutique', orders: 'Mes commandes', support: 'Retours et aide', account: 'Compte', signIn: 'Se connecter', signOut: 'Se déconnecter',
    search: 'Rechercher vêtements, chaussures, maison…', cart: 'Panier', notifications: 'Notifications', askNova: 'Demander à Nova', admin: 'Admin',
    addToCart: 'Ajouter au panier', added: 'Ajouté au panier', outOfStock: 'Rupture de stock', size: 'Taille', color: 'Couleur', qty: 'Quantité',
    checkout: 'Paiement', subtotal: 'Sous-total', discount: 'Remise', shipping: 'Livraison', total: 'Total', free: 'Gratuite',
    placeOrder: 'Passer la commande', continueShopping: 'Continuer mes achats', emptyCart: 'Votre panier est vide', reviews: 'Avis',
    sortBy: 'Trier par', filters: 'Filtres', results: 'résultats', loadMore: 'Voir plus', price: 'Prix', category: 'Catégorie',
    all: 'Tout', onSale: 'En promo', estimated: 'Estimée', confirmedSlot: 'Créneau confirmé', track: 'Suivre',
    assistantTitle: 'Nova, votre assistante shopping', assistantHint: 'Produits, tailles, livraison ou commandes',
    send: 'Envoyer', newChat: 'Nouvelle discussion', typeMessage: 'Écrire à Nova…', thinking: 'Réflexion',
    confirm: 'Confirmer', cancel: 'Annuler', save: 'Enregistrer', language: 'Langue', profile: 'Profil',
    status: {
      order_confirmed: 'Commande confirmée', confirmed: 'Confirmée', processing: 'En préparation', packed: 'Emballée', shipped: 'Expédiée',
      in_transit: 'En transit', at_local_distribution_center: 'Au centre de distribution', out_for_delivery: 'En cours de livraison',
      delivered: 'Livrée', delivery_failed: 'Échec de livraison', returned: 'Retournée', cancelled: 'Annulée',
    },
  },
  ar: {
    shop: 'تسوّق', orders: 'طلباتي', support: 'الإرجاع والدعم', account: 'الحساب', signIn: 'تسجيل الدخول', signOut: 'تسجيل الخروج',
    search: 'ابحث عن ملابس، أحذية، منزل…', cart: 'السلة', notifications: 'الإشعارات', askNova: 'اسأل نوفا', admin: 'الإدارة',
    addToCart: 'أضف إلى السلة', added: 'تمت الإضافة', outOfStock: 'غير متوفر', size: 'المقاس', color: 'اللون', qty: 'الكمية',
    checkout: 'إتمام الشراء', subtotal: 'المجموع الفرعي', discount: 'الخصم', shipping: 'الشحن', total: 'الإجمالي', free: 'مجاني',
    placeOrder: 'تأكيد الطلب', continueShopping: 'متابعة التسوق', emptyCart: 'سلتك فارغة', reviews: 'التقييمات',
    sortBy: 'ترتيب حسب', filters: 'الفلاتر', results: 'نتيجة', loadMore: 'عرض المزيد', price: 'السعر', category: 'الفئة',
    all: 'الكل', onSale: 'تخفيضات', estimated: 'تقديري', confirmedSlot: 'موعد مؤكد', track: 'تتبّع',
    assistantTitle: 'نوفا، مساعدتك في التسوق', assistantHint: 'اسأل عن المنتجات والمقاسات والتوصيل وطلباتك',
    send: 'إرسال', newChat: 'محادثة جديدة', typeMessage: 'اكتب لنوفا…', thinking: 'جارٍ التفكير',
    confirm: 'تأكيد', cancel: 'إلغاء', save: 'حفظ', language: 'اللغة', profile: 'الملف الشخصي',
    status: {
      order_confirmed: 'تم تأكيد الطلب', confirmed: 'مؤكد', processing: 'قيد التجهيز', packed: 'تم التغليف', shipped: 'تم الشحن',
      in_transit: 'في الطريق', at_local_distribution_center: 'في مركز التوزيع المحلي', out_for_delivery: 'خرج للتوصيل',
      delivered: 'تم التسليم', delivery_failed: 'تعذّر التسليم', returned: 'مُرتجع', cancelled: 'ملغى',
    },
  },
}

const Ctx = createContext(null)

export function I18nProvider({ children }) {
  const [lang, setLang] = useState(() => {
    try { return localStorage.getItem('ns_lang') || 'en' } catch { return 'en' }
  })
  const base = lang.startsWith('ar') ? 'ar' : lang === 'fr' ? 'fr' : 'en'
  const dir = base === 'ar' ? 'rtl' : 'ltr'
  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = dir
    try { localStorage.setItem('ns_lang', lang) } catch { /* ignore */ }
  }, [lang, dir])
  const value = useMemo(() => ({
    lang, setLang, dir,
    t: (k) => S[base][k] ?? S.en[k] ?? k,
    status: (k) => S[base].status[k] ?? S.en.status[k] ?? (k || '').replaceAll('_', ' '),
  }), [lang, base, dir])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export const useI18n = () => useContext(Ctx)
export const LANGS = [['en', 'English'], ['fr', 'Français'], ['ar', 'العربية'], ['ar-LB', 'لبناني']]
