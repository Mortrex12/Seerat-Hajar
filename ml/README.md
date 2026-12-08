# تدريب نموذج اللهجة الحساوية (Whisper + LoRA)

المسار من التسجيلات المصحّحة إلى نموذج يعمل على الخادم:

```
backend: python -m app.cli export-dataset ml/data/export     # مقاطع مصححة + موافقة تدريب فقط
ml:      python prepare_dataset.py data/export --out data/splits
ml:      python evaluate_wer.py --data data/splits --model large-v3-turbo        # خط الأساس
ml:      python train_lora.py --data data/splits --out output/hasawi-lora
ml:      python merge_and_convert.py --adapter output/hasawi-lora/adapter --out output/hasawi-ct2
ml:      python evaluate_wer.py --data data/splits --model output/hasawi-ct2     # بعد التدريب
backend: WHISPER_MODEL=<المسار>/output/hasawi-ct2
```

## قواعد لا نتنازل عنها

- **الفصل حسب المتحدث**: لا يظهر الراوي نفسه في التدريب والاختبار معاً، وإلا قاس الرقم حفظ الأصوات لا التعميم.
- **قِس خط الأساس أولاً**: نسبة خطأ Whisper الأصلي على اختبارنا الحساوي هي الرقم الذي يُعرض على الجهات، لا رقم تقديري.
- **البيانات حساسة**: مجلد `data/` يحوي أصواتاً غير مشفرة. احفظه على قرص مشفر واحذفه بعد التدريب. هو مستثنى من git.
- **الموافقة**: التصدير لا يشمل إلا من وافق على «استخدام التسجيل لتحسين النموذج»، ومن سحب موافقته يخرج من أي تدريب لاحق.

## العتاد

- التدريب: بطاقة 24 GB (مثل A10 أو 4090) تكفي بدفعة 8. على بطاقات أصغر خفّض `--batch` وارفع `--grad-accum`.
- التشغيل: النموذج المحوّل بدقة int8 يعمل على بطاقة 6 GB، أو على المعالج بسرعة أبطأ.
