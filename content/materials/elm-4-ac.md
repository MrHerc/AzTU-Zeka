# Mühazirə 4. Sinusoidal cərəyan dövrələri

## Əsas anlayışlar
- **Sinusoidal cərəyan** — qiyməti və istiqaməti zamana görə sinus qanunu ilə dövri dəyişən elektrik cərəyanıdır.
- **Amplituda** — sinusoidal kəmiyyətin bir dövr ərzində aldığı ən böyük qiymətdir.
- **Tezlik** — bir saniyədə baş verən tam rəqslərin sayıdır. Tezlik f hərfi ilə işarə olunur və herslə (Hs) ölçülür.
- **Effektiv qiymət** — eyni müqavimətdə eyni miqdarda istilik ayıran sabit cərəyanın qiymətinə bərabər olan kəmiyyətdir.
- **Reaktiv müqavimət** — induktivlik və tutumun dəyişən cərəyana göstərdiyi, enerji itkisi yaratmayan müqavimətdir.
- **Tam müqavimət** — dəyişən cərəyan dövrəsində aktiv və reaktiv müqavimətlərin birgə təsirini ifadə edən kəmiyyətdir. Tam müqavimət Z hərfi ilə işarə olunur.

## Sinusoidal kəmiyyətlər
Sinusoidal cərəyanın ani qiyməti amplituda, bucaq tezliyi və başlanğıc faza ilə təyin olunur. Bucaq tezliyi adi tezliklə ω = 2πf düsturu ilə əlaqəlidir. Azərbaycanın elektrik şəbəkəsində tezlik 50 Hs-dir.

> i(t) = Iₘ · sin(ωt + ψ)

## Effektiv qiymət
Ölçü cihazları və şəbəkənin nominal gərginliyi effektiv qiymətlə göstərilir. Sinusoidal kəmiyyətin effektiv qiyməti amplitudanın √2-yə nisbətinə bərabərdir.

> I = Iₘ / √2 ≈ 0,707 · Iₘ

Məsələn, məişət şəbəkəsinin 220 V gərginliyi effektiv qiymətdir, onun amplitudası isə təxminən 311 V-dur.

## Reaktiv müqavimətlər
İnduktiv müqavimət tezlik və induktivlik artdıqca artır, tutum müqaviməti isə tezlik və tutum artdıqca azalır. İnduktivlikdə cərəyan gərginlikdən 90° geri qalır, kondensatorda isə gərginliyi 90° qabaqlayır.

> X_L = 2πf · L,   X_C = 1 / (2πf · C)

## Tam müqavimət və rezonans
Ardıcıl RLC dövrəsində tam müqavimət aktiv müqavimətlə reaktiv müqavimətlərin fərqinin həndəsi cəminə bərabərdir. İnduktiv və tutum müqavimətləri bərabər olduqda gərginliklər rezonansı yaranır və dövrədə cərəyan maksimal olur.

> Z = √(R² + (X_L − X_C)²)

## Nümunə: tam müqavimətin hesablanması
Müqaviməti 40 Ω olan rezistor və induktivliyi 0,1 H olan sarğac ardıcıl birləşdirilərək 220 V, 50 Hs şəbəkəyə qoşulub. İnduktiv müqavimət X_L = 2π · 50 · 0,1 ≈ 31,4 Ω olur. Tam müqavimət Z = √(40² + 31,4²) ≈ 50,9 Ω, cərəyan isə I = 220 / 50,9 ≈ 4,3 A alınır.

## Üçfazalı dövrələr: ulduz və üçbucaq
Üçfazalı sistem tezliyi və amplitudası eyni olan, fazaca bir-birindən 120° sürüşmüş üç sinusoidal gərginlikdən ibarətdir. Generatorun və qəbuledicinin fazaları ulduz və ya üçbucaq şəklində birləşdirilir. Faza gərginliyi bir fazanın başlanğıcı ilə sonu arasındakı gərginlikdir, xətt gərginliyi isə iki xətt naqili arasındakı gərginlikdir. Ulduz birləşməsində xətt gərginliyi iki faza gərginliyinin vektor fərqinə bərabərdir, xətt və faza cərəyanları isə eynidir. Üçbucaq birləşməsində xətt və faza gərginlikləri eynidir, xətt cərəyanı isə iki faza cərəyanının vektor fərqinə bərabərdir. Vektor diaqramında iki faza vektoru arasındakı bucağın 120° olduğunu nəzərə alaraq bu fərqin modulunu tapmaq olar.

## Nümunə: ulduz birləşməsində gərginliklər
Simmetrik üçfazalı generatorun hər fazasının gərginliyi 127 V-dur və fazalar ulduz şəklində birləşdirilib. Xətt gərginliyi U_x = √3 · 127 ≈ 220 V alınır. Generatorun fazaları üçbucaq şəklində birləşdirilsəydi, xətt gərginliyi faza gərginliyinə, yəni 127 V-a bərabər olardı.

## Tipik səhvlər
Ən çox rast gəlinən səhv amplituda ilə effektiv qiyməti qarışdırmaqdır. İkinci tipik səhv bucaq tezliyi ω ilə adi tezlik f arasındakı fərqi unutmaqdır. Kalkulyatorda triqonometrik funksiyaları hesablayarkən dərəcə və radian rejiminə də diqqət etmək lazımdır.
