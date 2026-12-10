// Synthetic complaint letters for the OCR evaluation: 10 per language (English, Hindi, Kannada), each with the
// fields a person would fill in from it. All names, addresses and events are invented. These letters are not the
// 90-complaint redaction set and were not used to tune it. They were written by the same developer as the
// extraction rules, three phrasings per field, so the numbers are a best case for letters written this way.

const EN_MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const HI_MONTHS = ['जनवरी', 'फ़रवरी', 'मार्च', 'अप्रैल', 'मई', 'जून', 'जुलाई', 'अगस्त', 'सितंबर', 'अक्टूबर', 'नवंबर', 'दिसंबर']
const KN_MONTHS = ['ಜನವರಿ', 'ಫೆಬ್ರವರಿ', 'ಮಾರ್ಚ್', 'ಏಪ್ರಿಲ್', 'ಮೇ', 'ಜೂನ್', 'ಜುಲೈ', 'ಆಗಸ್ಟ್', 'ಸೆಪ್ಟೆಂಬರ್', 'ಅಕ್ಟೋಬರ್', 'ನವೆಂಬರ್', 'ಡಿಸೆಂಬರ್']
const DEVA = '०१२३४५६७८९'
const KANN = '೦೧೨೩೪೫೬೭೮೯'
const native = (s, digits) => String(s).replace(/\d/g, (d) => digits[d])
const pad = (n) => String(n).padStart(2, '0')

const DATES = [[2026, 3, 5], [2026, 2, 14], [2026, 4, 21], [2026, 1, 30], [2026, 5, 2], [2026, 3, 18], [2026, 6, 9], [2026, 2, 27], [2026, 4, 3], [2026, 5, 26]]
const LETTER_DATES = ['08.03.2026', '16.02.2026', '23.04.2026', '02.02.2026', '04.05.2026', '20.03.2026', '11.06.2026', '01.03.2026', '06.04.2026', '28.05.2026']

const EN = {
  name: ['Ananya Sharma', 'Priya Nair', 'Sneha Reddy', 'Meghana Gowda', 'Divya Menon', 'Shruti Patil', 'Pooja Iyer', 'Lakshmi Hegde', 'Rekha Shetty', 'Nandini Joshi'],
  age: [15, 17, 16, 22, 14, 19, 24, 13, 16, 20],
  father: ['Ramesh Sharma', 'Suresh Nair', 'Mahesh Reddy', 'Prakash Gowda', 'Ganesh Menon', 'Venkatesh Patil', 'Mohan Iyer', 'Ravi Hegde', 'Anil Shetty', 'Sunil Joshi'],
  mother: ['Sunita Sharma', 'Geetha Nair', 'Lata Reddy', 'Radha Gowda', 'Shobha Menon', 'Usha Patil', 'Kamala Iyer', 'Saroja Hegde', 'Vani Shetty', 'Asha Joshi'],
  school: ["St. Mary's High School", 'National Public School', 'Kendriya Vidyalaya Hebbal', 'Sri Sai Garments', 'Govt. Girls High School', 'Vijaya College', 'Infotech Solutions Pvt Ltd', 'Little Flower Convent', 'Sacred Heart Girls High School', 'Mount Carmel College'],
  works: [false, false, false, true, false, false, true, false, false, false],
  address: ['No. 14, 2nd Main Road, Jayanagar', 'House No. 7, 5th Cross, Malleshwaram', 'Flat 302, Lake View Apartments, Hebbal', 'No. 21, Temple Street, Basavanagudi', 'No. 9, 3rd Cross, Rajajinagar', 'No. 45, 8th Main, Indiranagar', 'No. 3, Church Road, Shivajinagar', 'No. 66, 1st Stage, BTM Layout', 'No. 12, Gandhi Bazaar, Basavanagudi', 'No. 88, 4th Block, Koramangala'],
  city: 'Bengaluru',
  pin: ['560041', '560003', '560024', '560004', '560010', '560038', '560051', '560068', '560004', '560034'],
  place: ['bus stand', 'tuition centre', 'metro station', 'bus stop', 'park', 'temple', 'market', 'school gate', 'railway station', 'shopping mall'],
  locality: ['Hebbal', 'Malleshwaram', 'Majestic', 'Yeshwanthpur', 'Jayanagar', 'Basavanagudi', 'Rajajinagar', 'Shivajinagar', 'Indiranagar', 'Koramangala'],
  station: ['Hebbal', 'Malleshwaram', 'Upparpet', 'Yeshwanthpur', 'Jayanagar', 'Basavanagudi', 'Rajajinagar', 'Shivajinagar', 'Indiranagar', 'Koramangala'],
  accused: [
    'about 30 years old, tall, with a beard and a red shirt',
    'around 40 years old, short and bald, in a blue uniform',
    'a young man of about 25 with spectacles and a black bag',
    'about 35 years old, thin, with a moustache and a white cap',
    'around 50 years old, heavy, wearing a grey safari suit',
    'about 20 years old, with long hair and a green jacket',
    'about 45 years old, dark, with a scar on his left cheek',
    'a man of about 28 on a black scooter, wearing a helmet',
    'about 32 years old, fair, in a yellow T-shirt and jeans',
    'around 38 years old, tall, with a grey beard and a brown bag',
  ],
}

const HI = {
  name: ['अंजलि वर्मा', 'प्रिया शर्मा', 'नेहा गुप्ता', 'पूनम यादव', 'रीना कुमारी', 'सीमा चौहान', 'कविता सिंह', 'ज्योति मिश्रा', 'आरती पांडे', 'सोनम राठौर'],
  age: [15, 17, 14, 21, 16, 19, 23, 13, 18, 16],
  father: ['राजेश वर्मा', 'सुरेश शर्मा', 'मनोज गुप्ता', 'रामपाल यादव', 'विनोद कुमार', 'अशोक चौहान', 'महेश सिंह', 'दिनेश मिश्रा', 'संजय पांडे', 'प्रदीप राठौर'],
  mother: ['सुनीता वर्मा', 'कमला शर्मा', 'गीता गुप्ता', 'शांति यादव', 'मीना देवी', 'ऊषा चौहान', 'सरोज सिंह', 'रेखा मिश्रा', 'अनीता पांडे', 'ममता राठौर'],
  school: ['सरस्वती विद्या मंदिर', 'राजकीय कन्या इंटर कॉलेज', 'दिल्ली पब्लिक स्कूल', 'श्रीराम गारमेंट्स', 'केंद्रीय विद्यालय', 'हिंदू कॉलेज', 'आर्यन टेक्नोलॉजी कंपनी', 'सर्वोदय कन्या विद्यालय', 'ज्ञान भारती पब्लिक स्कूल', 'दौलत राम कॉलेज'],
  works: [false, false, false, true, false, false, true, false, false, false],
  address: ['मकान नंबर 12, गली नंबर 4, लाजपत नगर', 'मकान नंबर 45, ब्लॉक सी, जनकपुरी', 'मकान नंबर 8, देव नगर, करोल बाग', 'मकान नंबर 23, पॉकेट 2, मयूर विहार', 'मकान नंबर 101, सेक्टर 7, रोहिणी', 'फ्लैट 4, सेक्टर 10, द्वारका', 'मकान नंबर 56, सरोजिनी नगर', 'मकान नंबर 9, पश्चिमी पटेल नगर', 'मकान नंबर 31, भोलानाथ नगर, शाहदरा', 'मकान नंबर 77, साकेत'],
  city: 'दिल्ली',
  pin: ['110024', '110058', '110005', '110091', '110085', '110075', '110023', '110008', '110032', '110017'],
  place: ['बस स्टैंड', 'कोचिंग सेंटर', 'मेट्रो स्टेशन', 'बाज़ार', 'पार्क', 'मंदिर', 'स्कूल गेट', 'रेलवे स्टेशन', 'मॉल', 'अस्पताल'],
  locality: ['लाजपत नगर', 'जनकपुरी', 'करोल बाग', 'मयूर विहार', 'रोहिणी', 'द्वारका', 'सरोजिनी नगर', 'पटेल नगर', 'शाहदरा', 'साकेत'],
  station: ['लाजपत नगर', 'जनकपुरी', 'करोल बाग', 'मयूर विहार', 'रोहिणी', 'द्वारका', 'सरोजिनी नगर', 'पटेल नगर', 'शाहदरा', 'साकेत'],
  accused: [
    'लगभग 30 साल का, लंबा, दाढ़ी वाला और लाल कमीज़ पहने हुए',
    'करीब 40 साल का, नाटा और गंजा, नीली वर्दी में',
    'लगभग 25 साल का युवक, चश्मा लगाए और काला बैग लिए हुए',
    'करीब 35 साल का, दुबला, मूँछों वाला और सफ़ेद टोपी पहने हुए',
    'लगभग 50 साल का, भारी शरीर वाला, स्लेटी सफ़ारी सूट में',
    'करीब 20 साल का, लंबे बालों वाला और हरी जैकेट पहने हुए',
    'लगभग 45 साल का, साँवला, बाएँ गाल पर निशान वाला',
    'करीब 28 साल का, काले स्कूटर पर, हेलमेट पहने हुए',
    'लगभग 32 साल का, गोरा, पीली टी-शर्ट और जींस में',
    'करीब 38 साल का, लंबा, सफ़ेद दाढ़ी वाला और भूरा बैग लिए हुए',
  ],
}

const KN = {
  name: ['ಅನನ್ಯ ಗೌಡ', 'ಸ್ಪಂದನಾ ಹೆಗಡೆ', 'ರಶ್ಮಿ ಶೆಟ್ಟಿ', 'ದೀಪಾ ನಾಯಕ್', 'ಪಲ್ಲವಿ ರಾವ್', 'ಸುಮಾ ಪಾಟೀಲ್', 'ಶ್ವೇತಾ ಕುಲಕರ್ಣಿ', 'ಭೂಮಿಕಾ ಭಟ್', 'ನಿಖಿತಾ ಜೋಶಿ', 'ಚೈತ್ರಾ ಮೂರ್ತಿ'],
  age: [15, 16, 14, 20, 17, 22, 13, 18, 16, 25],
  father: ['ರಮೇಶ್ ಗೌಡ', 'ಸುರೇಶ್ ಹೆಗಡೆ', 'ಮಂಜುನಾಥ್ ಶೆಟ್ಟಿ', 'ಪ್ರಕಾಶ್ ನಾಯಕ್', 'ಗಣೇಶ್ ರಾವ್', 'ಬಸವರಾಜ್ ಪಾಟೀಲ್', 'ಶ್ರೀನಿವಾಸ್ ಕುಲಕರ್ಣಿ', 'ನಾಗರಾಜ್ ಭಟ್', 'ಮೋಹನ್ ಜೋಶಿ', 'ಕೃಷ್ಣ ಮೂರ್ತಿ'],
  mother: ['ಸುನೀತಾ ಗೌಡ', 'ಗೀತಾ ಹೆಗಡೆ', 'ಲತಾ ಶೆಟ್ಟಿ', 'ರಾಧಾ ನಾಯಕ್', 'ಶೋಭಾ ರಾವ್', 'ಉಷಾ ಪಾಟೀಲ್', 'ಕಮಲಾ ಕುಲಕರ್ಣಿ', 'ಸರೋಜಾ ಭಟ್', 'ವಾಣಿ ಜೋಶಿ', 'ಆಶಾ ಮೂರ್ತಿ'],
  // [as named, as written in "I study at ..."]
  school: [['ಸರ್ಕಾರಿ ಪ್ರೌಢ ಶಾಲೆ', 'ಸರ್ಕಾರಿ ಪ್ರೌಢ ಶಾಲೆಯಲ್ಲಿ'], ['ಕೇಂದ್ರೀಯ ವಿದ್ಯಾಲಯ', 'ಕೇಂದ್ರೀಯ ವಿದ್ಯಾಲಯದಲ್ಲಿ'], ['ಸಂತ ಜೋಸೆಫ್ ಶಾಲೆ', 'ಸಂತ ಜೋಸೆಫ್ ಶಾಲೆಯಲ್ಲಿ'],
    ['ಶ್ರೀ ಸಾಯಿ ಗಾರ್ಮೆಂಟ್ಸ್', 'ಶ್ರೀ ಸಾಯಿ ಗಾರ್ಮೆಂಟ್ಸ್‌ನಲ್ಲಿ'], ['ವಿಜಯ ಕಾಲೇಜು', 'ವಿಜಯ ಕಾಲೇಜಿನಲ್ಲಿ'], ['ಇನ್ಫೋಟೆಕ್ ಕಂಪನಿ', 'ಇನ್ಫೋಟೆಕ್ ಕಂಪನಿಯಲ್ಲಿ'],
    ['ಸರ್ಕಾರಿ ಕನ್ನಡ ಶಾಲೆ', 'ಸರ್ಕಾರಿ ಕನ್ನಡ ಶಾಲೆಯಲ್ಲಿ'], ['ಮಹಾರಾಣಿ ಕಾಲೇಜು', 'ಮಹಾರಾಣಿ ಕಾಲೇಜಿನಲ್ಲಿ'], ['ಸದ್ವಿದ್ಯಾ ಶಾಲೆ', 'ಸದ್ವಿದ್ಯಾ ಶಾಲೆಯಲ್ಲಿ'], ['ಸುಮುಖ ಆಸ್ಪತ್ರೆ', 'ಸುಮುಖ ಆಸ್ಪತ್ರೆಯಲ್ಲಿ']],
  works: [false, false, false, true, false, true, false, false, false, true],
  address: ['ನಂ. 14, 2ನೇ ಮುಖ್ಯ ರಸ್ತೆ, ಜಯನಗರ', 'ನಂ. 7, 5ನೇ ಅಡ್ಡ ರಸ್ತೆ, ಮಲ್ಲೇಶ್ವರಂ', 'ನಂ. 302, ಕೆರೆ ರಸ್ತೆ, ಹೆಬ್ಬಾಳ', 'ನಂ. 21, ದೇವಸ್ಥಾನ ಬೀದಿ, ಬಸವನಗುಡಿ', 'ನಂ. 9, 3ನೇ ಅಡ್ಡ ರಸ್ತೆ, ರಾಜಾಜಿನಗರ', 'ನಂ. 45, 8ನೇ ಮುಖ್ಯ ರಸ್ತೆ, ಕುವೆಂಪುನಗರ', 'ನಂ. 3, ಚರ್ಚ್ ರಸ್ತೆ, ವಿಜಯನಗರ', 'ನಂ. 66, 1ನೇ ಹಂತ, ಬನಶಂಕರಿ', 'ನಂ. 12, ಗಾಂಧಿ ಬಜಾರ್, ಬಸವನಗುಡಿ', 'ನಂ. 88, 4ನೇ ಬ್ಲಾಕ್, ಯಶವಂತಪುರ'],
  city: ['ಬೆಂಗಳೂರು', 'ಬೆಂಗಳೂರು', 'ಬೆಂಗಳೂರು', 'ಬೆಂಗಳೂರು', 'ಬೆಂಗಳೂರು', 'ಮೈಸೂರು', 'ಮೈಸೂರು', 'ಬೆಂಗಳೂರು', 'ಬೆಂಗಳೂರು', 'ಬೆಂಗಳೂರು'],
  pin: ['560041', '560003', '560024', '560004', '560010', '570023', '570017', '560050', '560004', '560022'],
  // [as named, as written in "near ..."]
  place: [['ಬಸ್ ನಿಲ್ದಾಣ', 'ಬಸ್ ನಿಲ್ದಾಣದ'], ['ಟ್ಯೂಷನ್ ಕೇಂದ್ರ', 'ಟ್ಯೂಷನ್ ಕೇಂದ್ರದ'], ['ಮೆಟ್ರೋ ನಿಲ್ದಾಣ', 'ಮೆಟ್ರೋ ನಿಲ್ದಾಣದ'], ['ಮಾರುಕಟ್ಟೆ', 'ಮಾರುಕಟ್ಟೆಯ'], ['ಉದ್ಯಾನವನ', 'ಉದ್ಯಾನವನದ'],
    ['ದೇವಸ್ಥಾನ', 'ದೇವಸ್ಥಾನದ'], ['ಗ್ರಂಥಾಲಯ', 'ಗ್ರಂಥಾಲಯದ'], ['ರೈಲು ನಿಲ್ದಾಣ', 'ರೈಲು ನಿಲ್ದಾಣದ'], ['ಆಸ್ಪತ್ರೆ', 'ಆಸ್ಪತ್ರೆಯ'], ['ಸಿನಿಮಾ ಮಂದಿರ', 'ಸಿನಿಮಾ ಮಂದಿರದ']],
  // [as named, as written in "in ..."]
  locality: [['ಹೆಬ್ಬಾಳ', 'ಹೆಬ್ಬಾಳದಲ್ಲಿ'], ['ಮಲ್ಲೇಶ್ವರಂ', 'ಮಲ್ಲೇಶ್ವರಂನಲ್ಲಿ'], ['ಮೆಜೆಸ್ಟಿಕ್', 'ಮೆಜೆಸ್ಟಿಕ್‌ನಲ್ಲಿ'], ['ಯಶವಂತಪುರ', 'ಯಶವಂತಪುರದಲ್ಲಿ'], ['ಜಯನಗರ', 'ಜಯನಗರದಲ್ಲಿ'],
    ['ಕುವೆಂಪುನಗರ', 'ಕುವೆಂಪುನಗರದಲ್ಲಿ'], ['ವಿಜಯನಗರ', 'ವಿಜಯನಗರದಲ್ಲಿ'], ['ಬನಶಂಕರಿ', 'ಬನಶಂಕರಿಯಲ್ಲಿ'], ['ಬಸವನಗುಡಿ', 'ಬಸವನಗುಡಿಯಲ್ಲಿ'], ['ರಾಜಾಜಿನಗರ', 'ರಾಜಾಜಿನಗರದಲ್ಲಿ']],
  station: ['ಹೆಬ್ಬಾಳ', 'ಮಲ್ಲೇಶ್ವರಂ', 'ಉಪ್ಪಾರಪೇಟೆ', 'ಯಶವಂತಪುರ', 'ಜಯನಗರ', 'ಕುವೆಂಪುನಗರ', 'ವಿಜಯನಗರ', 'ಬನಶಂಕರಿ', 'ಬಸವನಗುಡಿ', 'ರಾಜಾಜಿನಗರ'],
  accused: [
    'ಸುಮಾರು 30 ವರ್ಷದವನು, ಎತ್ತರವಾಗಿದ್ದ, ಗಡ್ಡ ಇತ್ತು ಮತ್ತು ಕೆಂಪು ಅಂಗಿ ಧರಿಸಿದ್ದ',
    'ಸುಮಾರು 40 ವರ್ಷದವನು, ಕುಳ್ಳಗಿದ್ದ, ಬೋಳು ತಲೆ ಮತ್ತು ನೀಲಿ ಸಮವಸ್ತ್ರ ಧರಿಸಿದ್ದ',
    'ಸುಮಾರು 25 ವರ್ಷದ ಯುವಕ, ಕನ್ನಡಕ ಹಾಕಿದ್ದ ಮತ್ತು ಕಪ್ಪು ಚೀಲ ಹಿಡಿದಿದ್ದ',
    'ಸುಮಾರು 35 ವರ್ಷದವನು, ತೆಳ್ಳಗಿದ್ದ, ಮೀಸೆ ಇತ್ತು ಮತ್ತು ಬಿಳಿ ಟೋಪಿ ಹಾಕಿದ್ದ',
    'ಸುಮಾರು 50 ವರ್ಷದವನು, ದಪ್ಪಗಿದ್ದ, ಬೂದು ಬಣ್ಣದ ಸಫಾರಿ ಧರಿಸಿದ್ದ',
    'ಸುಮಾರು 20 ವರ್ಷದವನು, ಉದ್ದ ಕೂದಲು ಮತ್ತು ಹಸಿರು ಜಾಕೆಟ್ ಧರಿಸಿದ್ದ',
    'ಸುಮಾರು 45 ವರ್ಷದವನು, ಕಪ್ಪಗಿದ್ದ, ಎಡ ಕೆನ್ನೆಯ ಮೇಲೆ ಗಾಯದ ಗುರುತು ಇತ್ತು',
    'ಸುಮಾರು 28 ವರ್ಷದವನು, ಕಪ್ಪು ಸ್ಕೂಟರ್‌ನಲ್ಲಿ ಹೆಲ್ಮೆಟ್ ಹಾಕಿಕೊಂಡಿದ್ದ',
    'ಸುಮಾರು 32 ವರ್ಷದವನು, ಬೆಳ್ಳಗಿದ್ದ, ಹಳದಿ ಟೀ ಶರ್ಟ್ ಮತ್ತು ಜೀನ್ಸ್ ಧರಿಸಿದ್ದ',
    'ಸುಮಾರು 38 ವರ್ಷದವನು, ಎತ್ತರವಾಗಿದ್ದ, ಬಿಳಿ ಗಡ್ಡ ಮತ್ತು ಕಂದು ಚೀಲ ಇತ್ತು',
  ],
}

function english(i) {
  const d = EN
  const [y, m, day] = DATES[i]
  const v = i % 3
  const intro = [`My name is ${d.name[i]} and I am ${d.age[i]} years old.`, `I, ${d.name[i]}, aged ${d.age[i]}, am writing to report what happened to me.`, `My name is ${d.name[i]}. Age: ${d.age[i]} years.`][v]
  const parents = [`My father is ${d.father[i]} and my mother is ${d.mother[i]}.`, `My father's name is ${d.father[i]} and my mother's name is ${d.mother[i]}.`, `I am the daughter of ${d.father[i]} and ${d.mother[i]}.`][v]
  const school = d.works[i]
    ? [`I work at ${d.school[i]}.`, `I am employed at ${d.school[i]}.`, `I work in ${d.school[i]}.`][v]
    : [`I study in ${d.school[i]}.`, `I am a student of ${d.school[i]}.`, `I go to ${d.school[i]}.`][v]
  const address = [`I live at ${d.address[i]}, ${d.city} - ${d.pin[i]}.`, `My address is ${d.address[i]}, ${d.city} ${d.pin[i]}.`, `I am residing at ${d.address[i]}, ${d.city}, PIN ${d.pin[i]}.`][v]
  const incident = [
    `On ${day} ${EN_MONTHS[m - 1]} ${y}, at about 6 pm, I was near the ${d.place[i]} in ${d.locality[i]} when a man started following me.`,
    `On ${EN_MONTHS[m - 1]} ${day}, ${y}, when I was at the ${d.place[i]} in ${d.locality[i]}, a man came close to me and touched me.`,
    `On ${pad(day)}/${pad(m)}/${y} in the evening, near the ${d.place[i]}, ${d.locality[i]}, a man stopped me and harassed me.`,
  ][v]
  const accused = [`The man was ${d.accused[i]}.`, `The accused is ${d.accused[i]}.`, `He was ${d.accused[i]}.`][v]
  const account = `${incident} He said dirty things to me and tried to pull my hand. I shouted and he ran away. ${accused} I was very scared and told my family the same night.`
  const body = [intro, parents, school, address, '', account, '', 'I request you to register my complaint and take strict action.'].join('\n')
  const text = `To,\nThe Station House Officer,\n${d.station[i]} Police Station,\n${d.city}.\n\nDate: ${LETTER_DATES[i]}\n\nSubject: Complaint of sexual harassment\n\nRespected Sir/Madam,\n\n${body}\n\nYours faithfully,\n${d.name[i]}`
  return {
    id: `en-${pad(i + 1)}`, lang: 'en', text, body,
    truth: {
      name: d.name[i], age: String(d.age[i]), father_name: d.father[i], mother_name: d.mother[i], school_or_workplace: d.school[i],
      address: `${d.address[i]}, ${d.city}`, pincode: d.pin[i],
      'incident.date': `${y}-${pad(m)}-${pad(day)}`, 'incident.place': d.place[i], 'incident.locality': d.locality[i], accused: d.accused[i],
    },
  }
}

function hindi(i) {
  const d = HI
  const [y, m, day] = DATES[i]
  const v = i % 3
  const n = (s) => (i % 3 === 1 ? native(s, DEVA) : String(s))  // every third letter uses Devanagari digits
  const intro = [`मेरा नाम ${d.name[i]} है और मेरी उम्र ${n(d.age[i])} वर्ष है।`, `मैं ${d.name[i]}, उम्र ${n(d.age[i])} साल, आपको यह शिकायत लिख रही हूँ।`, `मेरा नाम ${d.name[i]} है। आयु: ${n(d.age[i])} वर्ष।`][v]
  const parents = [`मेरे पिता का नाम ${d.father[i]} है और माता का नाम ${d.mother[i]} है।`, `मेरे पिता ${d.father[i]} और मेरी माँ ${d.mother[i]} हैं।`, `मैं ${d.father[i]} और ${d.mother[i]} की बेटी हूँ।`][v]
  const school = d.works[i]
    ? [`मैं ${d.school[i]} में काम करती हूँ।`, `मैं ${d.school[i]} में नौकरी करती हूँ।`, `मैं ${d.school[i]} में काम करती हूँ।`][v]
    : [`मैं ${d.school[i]} में पढ़ती हूँ।`, `मैं ${d.school[i]} की छात्रा हूँ।`, `मैं ${d.school[i]} में कक्षा ${n(9)} में पढ़ती हूँ।`][v]
  const address = [`मेरा पता: ${n(d.address[i])}, ${d.city} - ${n(d.pin[i])} है।`, `मैं ${n(d.address[i])}, ${d.city} में रहती हूँ। पिन कोड ${n(d.pin[i])}।`, `पता - ${n(d.address[i])}, ${d.city}, पिन ${n(d.pin[i])}।`][v]
  const incident = [
    `दिनांक ${n(day)} ${HI_MONTHS[m - 1]} ${n(y)} को शाम लगभग ${n(6)} बजे मैं ${d.locality[i]} में ${d.place[i]} के पास थी, तभी एक आदमी मेरा पीछा करने लगा।`,
    `${n(pad(day))}-${n(pad(m))}-${n(y)} को जब मैं ${d.locality[i]} में ${d.place[i]} के पास थी, एक आदमी मेरे पास आया और मुझे छुआ।`,
    `${n(day)} ${HI_MONTHS[m - 1]} ${n(y)} की शाम ${d.place[i]} के पास, ${d.locality[i]} में, एक आदमी ने मुझे रोका और परेशान किया।`,
  ][v]
  const accused = [`वह आदमी ${d.accused[i]} था।`, `आरोपी ${d.accused[i]} है।`, `वह व्यक्ति ${d.accused[i]} था।`][v]
  const account = `${incident} उसने मुझसे गंदी बातें कीं और मेरा हाथ खींचने की कोशिश की। मैं चिल्लाई तो वह भाग गया। ${accused} मैं बहुत डर गई थी और उसी रात मैंने अपने परिवार को बताया।`
  const body = [intro, parents, school, address, '', account, '', 'कृपया मेरी शिकायत दर्ज करके कड़ी कार्रवाई करें।'].join('\n')
  const text = `सेवा में,\nथाना प्रभारी महोदय,\n${d.station[i]} थाना,\n${d.city}\n\nदिनांक: ${n(LETTER_DATES[i])}\n\nविषय: यौन उत्पीड़न की शिकायत\n\nमहोदय,\n\n${body}\n\nभवदीया,\n${d.name[i]}`
  return {
    id: `hi-${pad(i + 1)}`, lang: 'hi', text, body,
    truth: {
      name: d.name[i], age: String(d.age[i]), father_name: d.father[i], mother_name: d.mother[i], school_or_workplace: d.school[i],
      address: `${d.address[i]}, ${d.city}`, pincode: d.pin[i],
      'incident.date': `${y}-${pad(m)}-${pad(day)}`, 'incident.place': d.place[i], 'incident.locality': d.locality[i], accused: d.accused[i],
    },
  }
}

function kannada(i) {
  const d = KN
  const [y, m, day] = DATES[i]
  const v = i % 3
  const n = (s) => (i % 3 === 1 ? native(s, KANN) : String(s))  // every third letter uses Kannada digits
  const intro = [`ನನ್ನ ಹೆಸರು ${d.name[i]}. ನನಗೆ ${n(d.age[i])} ವರ್ಷ.`, `ನಾನು ${d.name[i]}, ವಯಸ್ಸು ${n(d.age[i])} ವರ್ಷ, ಈ ದೂರು ಬರೆಯುತ್ತಿದ್ದೇನೆ.`, `ನನ್ನ ಹೆಸರು ${d.name[i]}, ನನ್ನ ವಯಸ್ಸು ${n(d.age[i])} ವರ್ಷ.`][v]
  const parents = [`ನನ್ನ ತಂದೆಯ ಹೆಸರು ${d.father[i]} ಮತ್ತು ತಾಯಿಯ ಹೆಸರು ${d.mother[i]}.`, `ನನ್ನ ತಂದೆ ${d.father[i]}, ತಾಯಿ ${d.mother[i]}.`, `ನಾನು ${d.father[i]} ಮತ್ತು ${d.mother[i]} ಅವರ ಮಗಳು.`][v]
  const school = d.works[i]
    ? [`ನಾನು ${d.school[i][1]} ಕೆಲಸ ಮಾಡುತ್ತಿದ್ದೇನೆ.`, `ನಾನು ${d.school[i][1]} ಕೆಲಸ ಮಾಡುತ್ತೇನೆ.`, `ನಾನು ${d.school[i][1]} ಕೆಲಸ ಮಾಡುತ್ತಿದ್ದೇನೆ.`][v]
    : [`ನಾನು ${d.school[i][1]} ಓದುತ್ತಿದ್ದೇನೆ.`, `ನಾನು ${d.school[i][1]} ${n(9)}ನೇ ತರಗತಿಯಲ್ಲಿ ಓದುತ್ತಿದ್ದೇನೆ.`, `ನಾನು ${d.school[i][1]} ಓದುತ್ತೇನೆ.`][v]
  const address = [`ನನ್ನ ವಿಳಾಸ: ${n(d.address[i])}, ${d.city[i]} - ${n(d.pin[i])}.`, `ನಾನು ${n(d.address[i])}, ${d.city[i]} ಇಲ್ಲಿ ವಾಸವಾಗಿದ್ದೇನೆ. ಪಿನ್ ಕೋಡ್ ${n(d.pin[i])}.`, `ವಿಳಾಸ - ${n(d.address[i])}, ${d.city[i]}, ಪಿನ್ ${n(d.pin[i])}.`][v]
  const incident = [
    `${n(day)} ${KN_MONTHS[m - 1]} ${n(y)} ರಂದು ಸಂಜೆ ಸುಮಾರು ${n(6)} ಗಂಟೆಗೆ ನಾನು ${d.locality[i][1]} ${d.place[i][1]} ಬಳಿ ಇದ್ದಾಗ ಒಬ್ಬ ವ್ಯಕ್ತಿ ನನ್ನನ್ನು ಹಿಂಬಾಲಿಸಿದ.`,
    `${n(pad(day))}/${n(pad(m))}/${n(y)} ರಂದು ನಾನು ${d.locality[i][1]} ${d.place[i][1]} ಬಳಿ ಇದ್ದಾಗ ಒಬ್ಬ ವ್ಯಕ್ತಿ ನನ್ನ ಹತ್ತಿರ ಬಂದು ಮುಟ್ಟಿದ.`,
    `${KN_MONTHS[m - 1]} ${n(day)}, ${n(y)} ರಂದು ${d.locality[i][1]} ${d.place[i][1]} ಬಳಿ ಒಬ್ಬ ವ್ಯಕ್ತಿ ನನ್ನನ್ನು ತಡೆದು ಕಿರುಕುಳ ನೀಡಿದ.`,
  ][v]
  const accused = [`ಆ ವ್ಯಕ್ತಿ ${d.accused[i]}.`, `ಆರೋಪಿ ${d.accused[i]}.`, `ಆ ವ್ಯಕ್ತಿ ${d.accused[i]}.`][v]
  const account = `${incident} ಅವನು ನನಗೆ ಕೆಟ್ಟ ಮಾತುಗಳನ್ನಾಡಿ ನನ್ನ ಕೈ ಎಳೆಯಲು ಪ್ರಯತ್ನಿಸಿದ. ನಾನು ಕೂಗಿಕೊಂಡಾಗ ಅವನು ಓಡಿಹೋದ. ${accused} ನಾನು ತುಂಬಾ ಹೆದರಿದ್ದೆ ಮತ್ತು ಅದೇ ರಾತ್ರಿ ನನ್ನ ಮನೆಯವರಿಗೆ ತಿಳಿಸಿದೆ.`
  const body = [intro, parents, school, address, '', account, '', 'ದಯವಿಟ್ಟು ನನ್ನ ದೂರನ್ನು ದಾಖಲಿಸಿ ಕಠಿಣ ಕ್ರಮ ಕೈಗೊಳ್ಳಬೇಕೆಂದು ವಿನಂತಿ.'].join('\n')
  const text = `ಇವರಿಗೆ,\nಠಾಣಾಧಿಕಾರಿಗಳು,\n${d.station[i]} ಪೊಲೀಸ್ ಠಾಣೆ,\n${d.city[i]}.\n\nದಿನಾಂಕ: ${n(LETTER_DATES[i])}\n\nವಿಷಯ: ಲೈಂಗಿಕ ಕಿರುಕುಳದ ಬಗ್ಗೆ ದೂರು\n\nಮಾನ್ಯರೇ,\n\n${body}\n\nಇಂತಿ ನಿಮ್ಮ ವಿಶ್ವಾಸಿ,\n${d.name[i]}`
  return {
    id: `kn-${pad(i + 1)}`, lang: 'kn', text, body,
    truth: {
      name: d.name[i], age: String(d.age[i]), father_name: d.father[i], mother_name: d.mother[i], school_or_workplace: d.school[i][0],
      address: `${d.address[i]}, ${d.city[i]}`, pincode: d.pin[i],
      'incident.date': `${y}-${pad(m)}-${pad(day)}`, 'incident.place': d.place[i][0], 'incident.locality': d.locality[i][0], accused: d.accused[i],
    },
  }
}

export const LETTERS = [...Array(10).keys()].flatMap((i) => [english(i), hindi(i), kannada(i)])
export const FIELDS = ['name', 'age', 'father_name', 'mother_name', 'school_or_workplace', 'address', 'pincode', 'incident.date', 'incident.place', 'incident.locality', 'accused']
