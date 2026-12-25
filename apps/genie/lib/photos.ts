/**
 * One photo per dish name, in public/dishes/<slug>.webp (720 px wide) and, for phones, public/dishes/360/<slug>.webp. It shows the kind of dish, not a restaurant's plate.
 * The Pexels and Unsplash licences allow free use without credit; /credits names the photographers anyway.
 * A dish that isn't listed here shows its name instead: leave it out rather than use a photo of something else.
 */
export interface Photo {
  /** As named on the photo site. */
  author: string;
  from: 'Pexels' | 'Unsplash';
  source: string;
}

export const PHOTOS: Record<string, Photo> = {
  'aloo-paratha': { author: "Shootsaga", from: 'Pexels', source: 'https://www.pexels.com/photo/33428723/' },
  'bhel-puri': { author: "Calwin Veigas", from: 'Pexels', source: 'https://www.pexels.com/photo/35213277/' },
  'butter-chicken': { author: "Firefly", from: 'Pexels', source: 'https://www.pexels.com/photo/37295815/' },
  'chettinad-chicken': { author: "Athul Santhosh", from: 'Pexels', source: 'https://www.pexels.com/photo/35532821/' },
  'chicken-kathi-roll': { author: "Shootsaga", from: 'Pexels', source: 'https://www.pexels.com/photo/33430554/' },
  'chilli-paneer': { author: "Kunal Lakhotia", from: 'Pexels', source: 'https://www.pexels.com/photo/29631468/' },
  'chocolate-brownie': { author: "Gabriela Medeiros Chaves", from: 'Pexels', source: 'https://www.pexels.com/photo/11762843/' },
  'chole-bhature': { author: "Zoshua Colah", from: 'Unsplash', source: 'https://images.unsplash.com/photo-1788602564560-9bcbf0f9acb6' },
  'crab-masala': { author: "Change C C", from: 'Pexels', source: 'https://www.pexels.com/photo/20943890/' },
  'dabeli': { author: "Nourishmentdecoded", from: 'Pexels', source: 'https://www.pexels.com/photo/10675801/' },
  'dal-makhani': { author: "Drmkhawarnazir", from: 'Pexels', source: 'https://www.pexels.com/photo/37182513/' },
  'egg-biryani': { author: "Calvinseng", from: 'Pexels', source: 'https://www.pexels.com/photo/31537385/' },
  'egg-fried-rice': { author: "Studio D7", from: 'Pexels', source: 'https://www.pexels.com/photo/32845321/' },
  'fish-fry': { author: "Saveurssecretes", from: 'Pexels', source: 'https://www.pexels.com/photo/5410408/' },
  'fruit-custard': { author: "Msaimakin", from: 'Pexels', source: 'https://www.pexels.com/photo/40288988/' },
  'grilled-chicken-bowl': { author: "Alesia Kozik", from: 'Pexels', source: 'https://www.pexels.com/photo/6066052/' },
  'gulab-jamun': { author: "Swapnali Khaire", from: 'Pexels', source: 'https://www.pexels.com/photo/37294501/' },
  'hyderabadi-chicken-biryani': { author: "Kunal Lakhotia", from: 'Pexels', source: 'https://www.pexels.com/photo/28674660/' },
  'idli-sambar': { author: "Artistneha04", from: 'Pexels', source: 'https://www.pexels.com/photo/36854501/' },
  'jeera-rice': { author: "Kunal Lakhotia", from: 'Pexels', source: 'https://www.pexels.com/photo/28674713/' },
  'kadai-paneer': { author: "Dhiraj Jain", from: 'Pexels', source: 'https://www.pexels.com/photo/12737816/' },
  'kung-pao-chicken': { author: "Shootsaga", from: 'Pexels', source: 'https://www.pexels.com/photo/30708204/' },
  'lemon-rice': { author: "Shiva Kumar", from: 'Pexels', source: 'https://www.pexels.com/photo/4595316/' },
  'masala-dosa': { author: "Saveurssecretes", from: 'Pexels', source: 'https://www.pexels.com/photo/12392915/' },
  'medu-vada': { author: "Kunal Lakhotia", from: 'Pexels', source: 'https://www.pexels.com/photo/37421009/' },
  'millet-khichdi': { author: "Thomas Nahar", from: 'Pexels', source: 'https://www.pexels.com/photo/6363501/' },
  'mutton-biryani': { author: "Prabal", from: 'Pexels', source: 'https://www.pexels.com/photo/9609863/' },
  'mysore-masala-dosa': { author: "Smithanittur", from: 'Pexels', source: 'https://www.pexels.com/photo/39104603/' },
  'paneer-biryani': { author: "Prabal", from: 'Pexels', source: 'https://www.pexels.com/photo/9609859/' },
  'paneer-butter-masala': { author: "Harish P", from: 'Pexels', source: 'https://www.pexels.com/photo/11188417/' },
  'paneer-tikka-salad': { author: "Kunal Lakhotia", from: 'Pexels', source: 'https://www.pexels.com/photo/29173105/' },
  'pani-puri': { author: "Shahbaz Ansari", from: 'Pexels', source: 'https://www.pexels.com/photo/13063314/' },
  'pav-bhaji': { author: "Saveurssecretes", from: 'Pexels', source: 'https://www.pexels.com/photo/5410400/' },
  'prawn-curry': { author: "Asit202", from: 'Pexels', source: 'https://www.pexels.com/photo/9809033/' },
  'quinoa-salad': { author: "Andrea Udosic", from: 'Pexels', source: 'https://www.pexels.com/photo/2927823/' },
  'rasmalai': { author: "Neha U", from: 'Pexels', source: 'https://www.pexels.com/photo/39973385/' },
  'rava-upma': { author: "Jack Baghel", from: 'Pexels', source: 'https://www.pexels.com/photo/20408458/' },
  'rogan-josh': { author: "Prabal", from: 'Pexels', source: 'https://www.pexels.com/photo/9609846/' },
  'schezwan-fried-rice': { author: "Bishop Tamrakar", from: 'Pexels', source: 'https://www.pexels.com/photo/3926124/' },
  'vada-pav': { author: "Aditya Mara", from: 'Pexels', source: 'https://www.pexels.com/photo/17433337/' },
  'veg-dum-biryani': { author: "Ahmad No More", from: 'Pexels', source: 'https://www.pexels.com/photo/7593267/' },
  'veg-hakka-noodles': { author: "Bishop Tamrakar", from: 'Pexels', source: 'https://www.pexels.com/photo/3926135/' },
  'veg-manchurian': { author: "Kunal Lakhotia", from: 'Pexels', source: 'https://www.pexels.com/photo/28674530/' },
  'veg-thali-coastal': { author: "Saveurssecretes", from: 'Pexels', source: 'https://www.pexels.com/photo/14132112/' },
};
