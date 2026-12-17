// Gỡ dữ liệu giá (Coopmart / Bách Hóa Xanh) khỏi MongoDB của NauVi.
//
// Chạy thử (chỉ đếm, KHÔNG sửa gì):
//   mongosh "<MONGO_URI>" --quiet --eval "var MODE='dry'" scripts/bo_gia.js
// Chạy thật (bắt buộc đã sao lưu, ví dụ: mongodump --uri "<MONGO_URI>" --out backup_truoc_bo_gia):
//   mongosh "<MONGO_URI>" --quiet --eval "var MODE='run'; var BACKUP_DONE=true" scripts/bo_gia.js
//
// Chỉ $unset các trường giá và xóa collection price_records.
// KHÔNG xóa tài liệu nào của foods, ingredients, users, posts, prediction_logs.

const mode = (typeof MODE !== 'undefined') ? MODE : 'dry';
const priceFoods = { basePrice: "", currentPrice: "", priceHistory: "" };
const priceIngs = { basePrice: "", currentPrice: "" };
const has = (f) => ({ $or: Object.keys(f).map(k => ({ [k]: { $exists: true } })) });

const names = db.getCollectionNames();
const snapshot = () => ({
  foods_tong: db.foods.countDocuments({}),
  foods_con_truong_gia: db.foods.countDocuments(has(priceFoods)),
  ingredients_tong: db.ingredients.countDocuments({}),
  ingredients_con_truong_gia: db.ingredients.countDocuments(has(priceIngs)),
  users: db.users.countDocuments({}),
  posts: db.posts.countDocuments({}),
  prediction_logs: names.includes('prediction_logs') ? db.prediction_logs.countDocuments({}) : 0,
  price_records_ton_tai: names.includes('price_records'),
  price_records_so_tai_lieu: names.includes('price_records') ? db.price_records.countDocuments({}) : 0,
});

print('=== TRƯỚC ===');
printjson(snapshot());

if (mode !== 'run') {
  print('\n[CHẠY THỬ] Không có thay đổi nào được ghi. Để chạy thật dùng MODE=\'run\' và BACKUP_DONE=true.');
  quit(0);
}
if (typeof BACKUP_DONE === 'undefined' || BACKUP_DONE !== true) {
  print('\n[DỪNG] Chưa xác nhận sao lưu. Hãy chạy mongodump trước rồi đặt BACKUP_DONE=true.');
  quit(1);
}

const r1 = db.foods.updateMany({}, { $unset: priceFoods });
const r2 = db.ingredients.updateMany({}, { $unset: priceIngs });
print('\nfoods: đã sửa ' + r1.modifiedCount + ' tài liệu');
print('ingredients: đã sửa ' + r2.modifiedCount + ' tài liệu');
if (names.includes('price_records')) {
  db.price_records.drop();
  print('Đã xóa collection price_records');
}

print('\n=== SAU ===');
const namesAfter = db.getCollectionNames();
printjson({
  foods_tong: db.foods.countDocuments({}),
  foods_con_truong_gia: db.foods.countDocuments(has(priceFoods)),
  ingredients_tong: db.ingredients.countDocuments({}),
  ingredients_con_truong_gia: db.ingredients.countDocuments(has(priceIngs)),
  users: db.users.countDocuments({}),
  posts: db.posts.countDocuments({}),
  price_records_ton_tai: namesAfter.includes('price_records'),
});
