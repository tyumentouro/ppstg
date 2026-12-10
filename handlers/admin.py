@router.callback_query(AdminCB.filter(F.action == "sync"))
async def admin_sync(q: CallbackQuery):
    try:
        items = await api.fetch_items(force=True)
        cats = await api.categories()
        await q.message.answer(
            f"🔄 Данные получены из api.php: товаров {len(items)}, категорий {len(cats)}."
        )
    except Exception as e:
        log.exception("api fetch failed")
        await q.message.answer(f"⚠️ Не удалось получить данные: {e}")
    await q.answer()
