# STT vocabulary hints: before and after

Model `mlx-community/whisper-large-v3-turbo-q4`, language forced to Hindi, 10 clips (10 synthetic Piper Hindi-male, 0 team recordings).

**Option word recognised: 0/10 without hints, 6/10 with hints.**

Synthetic speech is cleaner than real calls, so treat this as a direction, not a field result.

How to read it: "recognised" means the exact option word appears in the transcript. Without hints,
Whisper (forced to Hindi) often writes English words in Devanagari (for example motorcycle as
मोटरसाइकल), which the agent can still sometimes understand. With hints it writes the form's own option
words, so the agent can match answers exactly. Part of the gain is spelling, not hearing.

| source | expected | without hints | with hints |
|---|---|---|---|
| piper | electric scooter | no: वी पाज इलेक्टिक्स कुता हाई | yes: We pass electric scooter high |
| piper | swiftdrop | no: में स्विफ्ट दप में काम कानत शात हून. | no: Main Swift, Dap Main Kaam Kaanat Shatahoon |
| piper | tally | no: मद्धत अले अकांतिन कोस्ट शाहिया | no: Madhah Tali accounting cost shahyah |
| piper | 2bhk | no: मध्धदू B H की इत्शाहिया, दो B H के. | yes: Madhadoo BHK, 2BHK, |
| piper | motorcycle | no: बीय वी कल मुटसाकल हाई | yes: We are vehicle, motorcycle, high |
| piper | evening | no: में वीक दी इरनें बात्च में नाहंगा | no: Main weekday iranin batmanahanga |
| piper | applied | no: मिया धाय दिन लासंस अप्लाय धाय. | yes: Mia Dhyden lessons applied high |
| piper | nesteasy | no: बेन नेसी सीगा दी हुन तहा हून | yes: Ben NestEasy SiegerDihundTahaHun |
| piper | beautician | no: वद्ध ब्यूतिशन कोस कान हाए | yes: but the beautician cost can high. |
| piper | night | no: मैं शिफ्त नायद होने चाहिया है | no: मैं शिफ्टनायद होने चाहिया है |
