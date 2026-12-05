import unittest

from app import app as flask_app, db, execute


class MurajiSmokeTests(unittest.TestCase):
    def setUp(self):
        flask_app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.client = flask_app.test_client()

    def test_home_and_grade_pages_render(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        for slug in ("grade-1", "grade-6", "grade-7", "grade-9", "grade-10", "grade-12"):
            response = self.client.get(f"/grade/{slug}")
            self.assertEqual(response.status_code, 200, slug)

    def test_admin_requires_login(self):
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        self.assertIn("دخول المدير".encode(), response.data)

    def test_quiz_answer_is_checked_on_server(self):
        c = db()
        cursor = execute(c, "INSERT INTO questions(question,subject,track,answer,grade) VALUES(?,?,?,?,?)",
                         ("ما عاصمة السودان؟", "الجغرافيا", "مشترك", "الخرطوم", "grade-12"))
        question_id = cursor.lastrowid
        c.commit()
        c.close()
        try:
            good = self.client.post("/check-answer", json={
                "question_id": question_id, "grade": "grade-12", "answer": " الخرطوم "
            })
            bad = self.client.post("/check-answer", json={
                "question_id": question_id, "grade": "grade-12", "answer": "مدني"
            })
            self.assertTrue(good.get_json()["correct"])
            self.assertFalse(bad.get_json()["correct"])
        finally:
            c = db()
            execute(c, "DELETE FROM questions WHERE id=?", (question_id,))
            c.commit()
            c.close()

    def test_invalid_grade_is_rejected(self):
        response = self.client.post("/check-answer", json={
            "question_id": 1, "grade": "not-a-grade", "answer": "anything"
        })
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
