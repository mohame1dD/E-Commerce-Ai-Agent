import { useRef, useState } from 'react'
import { Camera, X } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { api, upload } from '../lib/api'
import { useStore } from '../lib/store'
import { ErrorBox, ProductCard, Spinner } from './ui'

export default function usePhotoSearch() {
  const { user } = useStore()
  const nav = useNavigate()
  const fileRef = useRef(null)
  const [preview, setPreview] = useState(null)
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState(null)
  const [err, setErr] = useState(null)
  const pick = () => (user?.role === 'customer' ? fileRef.current?.click() : nav('/login'))
  const run = async (file) => {
    if (!file) return
    setErr(null); setRes(null); setBusy(true); setPreview(URL.createObjectURL(file))
    try {
      const a = await upload('/chat/attachments', file)
      setRes(await api('/products/visual-search', { method: 'POST', body: { attachment_id: a.attachment_id } }))
    } catch (e) { setErr(e) } finally { setBusy(false); if (fileRef.current) fileRef.current.value = '' }
  }
  const clear = () => { setPreview(null); setRes(null); setErr(null) }
  const button = (
    <>
      <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp,image/gif" className="sr-only" id="photo-search" onChange={(e) => run(e.target.files?.[0])} />
      <button type="button" className="btn-ghost btn-sm" onClick={pick}><Camera className="h-4 w-4" aria-hidden />Search with a photo</button>
    </>
  )
  const panel = preview && (
        <section className="card mb-5 p-4" aria-label="Photo search results">
          <div className="mb-3 flex flex-wrap items-start gap-3">
            <img src={preview} alt="Your photo" className="h-20 w-20 shrink-0 rounded-ctl border border-line object-cover" />
            <div className="min-w-0 flex-1">
              <p className="font-semibold">Similar items from our catalog</p>
              {busy && <Spinner label="Looking at your photo" className="mt-1" />}
              {res?.attributes?.description && <p className="text-sm text-muted">{res.attributes.description}</p>}
              {res?.attributes?.item_type && (
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {[res.attributes.item_type, ...res.attributes.colors, ...res.attributes.attributes].map((t) => <span key={t} className="chip">{t}</span>)}
                </div>
              )}
              {res?.colour_filter_relaxed && <p className="mt-1 text-[13px] text-muted">No exact colour match, so these are close styles in other colours.</p>}
            </div>
            <button className="rounded-ctl p-2 hover:bg-canvas" onClick={clear} aria-label="Close photo search"><X className="h-4 w-4" /></button>
          </div>
          <ErrorBox error={err} />
          {res?.note && <p className="text-sm">{res.note}</p>}
          {res?.items?.length > 0 && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">{res.items.map((p) => <ProductCard key={p.product_id} p={p} />)}</div>
          )}
          {res && !res.items?.length && !res.note && <p className="text-sm text-muted">No similar items found. Try another photo or ask Nova.</p>}
        </section>
  )
  return { button, panel }
}
