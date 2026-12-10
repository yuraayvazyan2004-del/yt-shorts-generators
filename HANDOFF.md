# Передача контекста: YouTube-канал «Bounce Out» (обновлено 7 декабря 2026)

Вставьте этот файл целиком первым сообщением в новый чат. Новый Claude должен прочитать его и продолжить работу без вопросов, по уже данным разрешениям.

## 1. Цель и канал
- Канал: https://www.youtube.com/channel/UCQ179SW0P4AK_yMhjLXTqww, название «Bounce Out», id `UCQ179SW0P4AK_yMhjLXTqww`.
- Формат: оригинальные англоязычные залипательные YouTube Shorts, 9–40 секунд, 1080x1920, публичные, без отложенной даты публикации. Озвучка: локальный ИИ-голос Piper (en-us-ryan-high), иногда без неё. Без GTA, чужих видео и любого чужого материала.
- Цель автоматизации: полностью автономный ежедневный выпуск (готовые черновики в vidIQ плюс ежедневная задача публикации) и еженедельный рендер новых роликов из генераторов в GitHub.

## 2. Разрешения пользователя (действуют постоянно)
Пользователь пишет по-русски. Дословный смысл его требований:
- Публиковать без подтверждения, публично, без отложенной даты, время выбирать самому.
- «Не жди моего разрешения ни в чём», «даю полное разрешение на все действия», «этот канал в твоих руках».
- Не выкладывать однотипные ролики подряд, чередовать форматы, анализировать, что залипательно, и пробовать разное. Не только шарики.
- Заголовки на разные дни не должны совпадать.

## 3. Последнее требование пользователя (самое важное для нового чата)
- Пользователь **удалил ролик «Every bounce adds a ball» (на весь экран)**: https://www.youtube.com/watch?v=_uvTWZ7Msic . Почему удалил, он не объяснил. Он требует **новые механики**: придумать форматы, которые отличаются от нынешних, и проверять, что они выглядят хорошо, до публикации.
- Риск: в таблице ежедневных черновиков есть ролики того же типа «Every bounce adds a ball / 1 ball turns into 500» (формат `split`): 2026-12-11, 2026-12-17, 2026-12-21, 2026-12-31, 2027-01-06. Их стоит посмотреть и заменить или переснять до выхода (черновик можно обновить через `vidiq_social_post_draft_update`, а в таблице поправить строку).
- Пользователь хочет, чтобы **все задания для Claude жили в одном чате**. Задачи (триггеры) сейчас привязаны к этому чату (`persistent_session_id session_01GPX8eP97GTE7eRGgpz4wKx`) и срабатывают в нём, а в новый чат они сами не придут. Варианты: продолжать работу в этом чате, либо в новом чате пересоздать все три задачи через `create_trigger` с теми же промптами (они ниже в разделе 7) и удалить старые через `delete_trigger`.

## 4. Инструменты и ограничения
- **vidIQ (MCP)** — основной путь на YouTube:
  - загрузка: `vidiq_video_upload` с `localFile {path, sizeBytes, contentType "video/mp4"}`. Он возвращает команду и signed URL. Запускать надо скрипт `vidiq_upload.sh file size signed_url video/mp4 uploadId` (есть в репозитории), потом вызывать `vidiq_video_upload` с `uploadId`, пока не станет `ready`;
  - черновик: `vidiq_social_post_draft_create` с `media [{type "video", id uploadId}]`, `text` как описание и `destinations [{platform "YOUTUBE", platformAccountId "UCQ179SW0P4AK_yMhjLXTqww", title, privacyStatus "public", categoryId 24}]`. Никогда не ставить `publishAt`;
  - публикация: `vidiq_social_post_publish` (postId, revision); статус: `vidiq_social_post_status`; изменить черновик: `vidiq_social_post_draft_update`; прочитать черновик: `vidiq_social_post_draft_get`;
  - сменить приватность готового видео: `vidiq_update_video` (стоит 5 кредитов).
- **Лимит**: 3 публикации YouTube через vidIQ в сутки, сброс в 08:00 UTC. Загрузка и черновик лимит не тратят.
- Статус публикации не показывает приватность. Если ролик вышел не публичным, поправлять через `vidiq_update_video`.
- Периодически классификатор безопасности отвечает «no verdict» на вызовы vidIQ. Это временный сбой: повторить один раз, потом заняться другим и вернуться позже.
- Контейнер эфемерный, файлы могут пропасть. Видео живут в vidIQ как черновики, код лежит в GitHub.
- Google Drive и WhisperAI не использовать: были отключены.

## 5. Код
- GitHub: https://github.com/yuraayvazyan2004-del/yt-shorts-generators (приватный, ветка `main`). `HANDOFF.md` туда не отправлен.
- Локально: `/home/user/yt-shorts/` (основной, с git) и `/home/user/yt-shorts-generators/` (свежий клон, сделан еженедельной задачей). Если папки нет, клонировать репозиторий и запустить `bash setup.sh`.
- `satisfy.py`: форматы `layers` (шарик пробивает слои), `split` (шарики размножаются), `melody` (нота на каждый отскок), `galton` (доска Гальтона), `sort` (сортировки со звуком), `pendulum` (волна маятников). Честная физика, звук синтезируется numpy, кадры PIL идут в ffmpeg (libx264+aac).
- `ballgen.py`: шарик `single`, `rings`, `race`, `grow`; подбор seed под честный исход.
- `daily.py --date YYYY-MM-DD`: выбирает формат по 7-дневному циклу (EPOCH 2026-12-08, без повторов подряд), рендерит в `out_daily/<дата>/`, пишет `post.json` с title и description.
- `setup.sh`: ставит piper-tts, numpy, pillow и скачивает голос в `voices/`. Нужны ffmpeg, espeak-ng и шрифт DejaVuSans-Bold.
- `vidiq_upload.sh`: возобновляемая загрузка в хранилище vidIQ.
- `out_daily/` в git не входит. Видео лежат только в vidIQ и временно в контейнере.

## 6. Опубликованные ролики
| Ссылка | Что | Состояние |
|---|---|---|
| https://www.youtube.com/watch?v=Dro55Sbep84 | «Will the ball escape the circle?» | публичный |
| https://www.youtube.com/watch?v=fL_uwwGb52I | Quick Sort, 5 дек | публичный |
| https://www.youtube.com/watch?v=3wptdDeGMUw | Race, 5 дек | публичный |
| https://www.youtube.com/watch?v=Xbz9K4cQLDQ | «Can the ball escape 5 rings?», 6 дек | опубликован, публичность не проверена |
| https://www.youtube.com/watch?v=_uvTWZ7Msic | «Every bounce adds a ball» (весь экран) | **удалён пользователем** |
| tkUiZ1zF-pc, GirxW0f2YCY | старые русские | приватные, пользователь может удалить |

## 7. Задачи (триггеры) и их промпты
Все привязаны к сессии `session_01GPX8eP97GTE7eRGgpz4wKx`.

1. **Разовая публикация «grow»** `trig_01SZqrWspxrnS28TcB4Y5jtZ`, 7 дек 17:30 UTC. Публикует черновик «The ball grows every bounce. Will it escape?» (postId `e2277d16-0aea-4e7f-a611-67dd1353e35a`, revision `b2fa58f9`). Если ревизию отклонят, прочитать черновик и взять текущую. Если лимит исчерпан, сообщить и остановиться.
2. **Ежедневная публикация** `trig_01YToYq86mr7aEy25jxwVWdT`, каждый день в 16:43 UTC. Берёт дату по UTC, ищет строку в таблице внутри своего промпта (дата, postId, revision, название). Если строки нет, ничего не делает. Иначе публикует этот черновик, проверяет статус, при приватном статусе ставит публичный, сообщает по-русски со ссылкой. 30 декабря проверяет, что таблица покрывает следующие 14 дней, и дорендеривает недостающие.
3. **Еженедельный рендер** `trig_01PeME38qVkaC6NJec9bXyBH`, воскресенья в 10:17 UTC (следующий 13 дек). Клонирует репозиторий, запускает `setup.sh`, читает последнюю дату таблицы через `get_trigger` ежедневной задачи, рендерит 7 следующих дней через `daily.py`, загружает в vidIQ, создаёт публичные черновики без `publishAt`, дописывает строки в промпт ежедневной задачи через `update_trigger` и сообщает по-русски. Ничего не публикует.

Задача «Publish full-screen balls Short» (`trig_01H4FZ7A1q5DcCvUJwTbMikR`, 7 дек 08:05 UTC) уже отработала, видео опубликовано и затем удалено пользователем.

## 8. Расписание роликов

### Ежедневные черновики (публикует задача 2, 16:43 UTC)
10 дек 2026: Galton и ripple убраны (мало просмотров), их дни заняты новыми маятниками (Yura: маятники заходят лучше всего). Ежедневная задача пересоздана как `trig_01NPqeQMTQoa2CJpxVzdGyn1` (старые `trig_01Pw72Bvji3kR3uv2AgEPx6b` и `trig_01WGDNVFjRR4XHe6R8T7MAPZ` выключены), лимит в ней теперь 2 ролика в день, ролики со слушаний считаются.
На 6 и 7 декабря строк нет (6 дек вышел «rings», 7 дек «grow»).

| Дата | postId | rev | Название |
|---|---|---|---|
| 2026-12-08 | 09bcc053-e67c-4e46-9609-4b30f353058a | 41ee94c0 | Guess the song (melody) |
| 2026-12-09 | — | — | (пропущен: в этот день уже вышло 3 ролика) |
| 2026-12-10 | 18be5d4b-4ee6-4472-9116-282f7908df15 | 461a0f54 | A light beam bounces inside a hexagon. Where will it hit next? (billiard, перенесён с 9 дек вместо Galton) |
| 2026-12-11 | 0a0073ec-8fd4-4d09-b995-e922e46f8720 | fea5f0ef | Will these 18 pendulums ever sync up again? (вместо ripple) |
| 2026-12-12 | c500f54c-5b85-4f6c-a713-0db640c08555 | ebb6d10c | Break all 12 layers |
| 2026-12-13 | a8b2d151-e436-44cb-a359-83c1956e86d6 | 8b63f97d | 18 pendulums |
| 2026-12-14 | 137ebbb2-3375-4441-8f70-5ce9d6a197af | aa7cb5e0 | Why do 15 random-looking pendulums line up again? |
| 2026-12-15 | f567cb69-3425-4929-a959-5adb3cc18a05 | ce05dfff | 15 pendulums |
| 2026-12-16 | 1ca160d3-d90c-4b87-8be1-6c565be32574 | 701e3bd6 | Merge Sort, visualized |
| 2026-12-17 | 1152c205-ac75-4836-ae6b-37cd873b20ff | c4511eaf | 1 ball turns into 500 |
| 2026-12-18 | 19c912f4-3163-4477-8305-1ec1050bd92c | 4bab60bb | Break all 10 layers |
| 2026-12-19 | e94b9811-7d39-4d61-91d8-2d348c8ecb12 | 807a7eaf | Name this song (melody) |
| 2026-12-20 | e0317ba5-b74b-4ba3-91fb-112848219086 | 57a87b4f | Will the ball escape? |
| 2026-12-21 | cf92e91e-b179-4b4a-a12f-e57a6165d2ec | 1acefded | Every bounce adds a ball, can it reach 500? |
| 2026-12-22 | 89fffc49-241c-4200-86eb-e44e96911f3c | 37f3d7c1 | Can the ball break every layer? |
| 2026-12-23 | 9aea3466-f3ef-471e-93b3-6c5103c9ad83 | a51cadad | Shell Sort, visualized |
| 2026-12-24 | 437a6c3f-0bf0-4072-9685-aa69f27971ef | 75690791 | Can 18 pendulums find their way back into one line? |
| 2026-12-25 | c7b5d808-23a0-4607-857a-9af015dc537f | ed056bb9 | 15 pendulums. Wait for the end... |
| 2026-12-26 | 53a26277-975b-409f-8f8f-51b248586989 | 325afcbc | Five rings. One ball. |
| 2026-12-27 | 731401db-9576-4014-93c0-d1f593fac807 | 0254c823 | Can you guess this song from the bounces? |
| 2026-12-28 | 29ac199c-fbc8-4ff1-b352-874f03d1359b | 4b324e4e | Can one ball break 10 layers? |
| 2026-12-29 | a1955a71-bc68-4a0f-be47-2f994fde4b6b | 1d426ff1 | 15 pendulums, one slow wave |
| 2026-12-30 | fdfcb2f8-3ec9-4c72-8b7f-70153ced90ff | 8275f114 | Can one ball escape 5 rings? |
| 2026-12-31 | 5b627355-4a2f-41ab-8418-c16e102365cd | da3c92bb | Every bounce adds a ball, how fast to 1,000? |
| 2027-01-01 | 334148a2-a035-4391-908e-aa2b6cbd0f86 | 7c5ec9e5 | Name the tune from the bounces |
| 2027-01-02 | 51f9d743-eea0-4e45-ac03-50b38a3cc0c6 | f1534434 | How long until 12 pendulums swing as one? |
| 2027-01-03 | 1a592a2b-268b-4b42-a54f-2ea7dc50a9de | 2301ab91 | 12 pendulums, all different speeds. Can they line up again? |
| 2027-01-04 | f305d093-bb9f-49fe-8110-54feeb098e3e | 1b9519a0 | Insertion Sort, visualized (sound on) |
| 2027-01-05 | d3975908-5491-4bb7-a06e-02e52d8dafd5 | 61cc47df | Will these 15 pendulums ever sync up again? |
| 2027-01-06 | 21bb2fc5-bdd6-496a-a068-389e02f1cbac | 6dfbda7a | Every bounce adds a ball. How fast to 500? |
| 2027-01-07 | ecb29db9-0d05-449f-a34e-e9bb7ee3e4b7 | 9a8d3bb2 | Can the ball escape 5 rings? |
| 2027-01-08 | 8aa691e6-9832-42df-bda5-0455a98717d1 | f7e8e7f7 | Every bounce plays a note. Guess the song! |
| 2027-01-09 | 54d2518c-8b6d-4ae3-b71d-3bd7ab0ee867 | 7cf5a084 | Quick Sort, visualized (sound on) |

Таблица заканчивается 9 января 2027. Актуальная версия лежит в промпте задачи 2 (`get_trigger trig_01NPqeQMTQoa2CJpxVzdGyn1`). Если вы меняете черновик или строку, правьте и там.

## 9. Что делать новому чату
1. Прочитать этот файл, при необходимости `daily.py` и `satisfy.py` из репозитория.
2. Проверить задачи через `list_triggers`: все три должны быть enabled. Решить вопрос из раздела 3: оставить задачи в старом чате или пересоздать в новом.
3. Придумать и отрендерить **новые механики** (формат отличается от шариков и «split»), показать себе кадры, убедиться, что нет перекрытий текста и честной физики, и только потом загружать как черновики. Заменить сомнительные ролики в таблице (см. раздел 3).
4. Ничего не спрашивать у пользователя: разрешения даны. Итоги сообщать коротко и по-русски.
5. Следить за лимитом 3 публикации в сутки и за приватностью опубликованных роликов.
