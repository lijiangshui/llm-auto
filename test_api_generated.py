import pytest
import requests
import json
from typing import Any

BASE_URL = "http://localhost:8080/api/v1"


@pytest.fixture(scope="session")
def api_client():
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    return session


@pytest.fixture
def sample_user_data():
    return {
        "username": "testuser_001",
        "email": "testuser_001@example.com",
        "password": "password123",
        "age": 25,
    }


@pytest.fixture
def created_user(api_client, sample_user_data):
    url = f"{BASE_URL}/users"
    resp = api_client.post(url, json=sample_user_data)
    assert resp.status_code == 201, f"创建用户失败: {resp.text}"
    data = resp.json()
    assert data.get("data") is not None
    yield data["data"]
    if data["data"].get("id"):
        api_client.delete(f"{BASE_URL}/users/{data['data']['id']}")


class TestUsersGet:
    """获取所有用户列表 (GET /users)"""

    def test_get_users_success(self, api_client, created_user, sample_user_data):
        url = f"http://localhost:8080/api/v1/users"
        params = {"page": 1, "size": 10}

        # 发送请求
        resp = api_client.get(url, params=params)

        # 断言 HTTP 状态码
        assert resp.status_code == 200, \
            f"期望状态码 200, 实际 {resp.status_code}: {resp.text}"

        # 断言响应头 Content-Type
        assert "application/json" in resp.headers.get("Content-Type", ""), \
            "响应 Content-Type 不是 application/json"

        # 断言响应体 JSON 结构
        data = resp.json()
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['data'], list), "字段 data 应该是数组类型"
        assert isinstance(data['total'], int), "字段 total 应该是整数类型"

    def test_get_users_error_500(self, api_client):
        """服务器内部错误"""
        url = f"http://localhost:8080/api/v1/users"

        resp = api_client.get(url)

        # 断言错误状态码
        assert resp.status_code == 500, \
            f"期望状态码 500, 实际 {resp.status_code}"

        # 断言错误响应结构
        data = resp.json()
        # 断言必填字段 'code' 存在
        assert "code" in data, "响应缺少必填字段: code"
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        # 断言必填字段 'message' 存在
        assert "message" in data, "响应缺少必填字段: message"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['details'], str), "字段 details 应该是字符串类型"
        assert len(data['details']) > 0, "字段 details 不应为空字符串"



class TestUsersPost:
    """创建新用户 (POST /users)"""

    def test_post_users_success(self, api_client, created_user, sample_user_data):
        url = f"http://localhost:8080/api/v1/users"
        payload = {
            "username": 'zhangsan',
            "email": 'zhangsan@example.com',
            "password": 'password123',
            "age": 25,
        }

        # 发送请求
        resp = api_client.post(url, json=payload)

        # 断言 HTTP 状态码
        assert resp.status_code == 201, \
            f"期望状态码 201, 实际 {resp.status_code}: {resp.text}"

        # 断言响应头 Content-Type
        assert "application/json" in resp.headers.get("Content-Type", ""), \
            "响应 Content-Type 不是 application/json"

        # 断言响应体 JSON 结构
        data = resp.json()
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['data'], dict), "字段 data 应该是对象类型"
        # 断言必填字段 'id' 存在
        assert "id" in data['data'], "响应缺少必填字段: id"
        assert isinstance(data['data']['id'], int), "字段 id 应该是整数类型"
        # 断言必填字段 'username' 存在
        assert "username" in data['data'], "响应缺少必填字段: username"
        assert isinstance(data['data']['username'], str), "字段 username 应该是字符串类型"
        assert len(data['data']['username']) > 0, "字段 username 不应为空字符串"
        # 断言必填字段 'email' 存在
        assert "email" in data['data'], "响应缺少必填字段: email"
        assert isinstance(data['data']['email'], str), "字段 email 应该是字符串类型"
        assert len(data['data']['email']) > 0, "字段 email 不应为空字符串"
        assert isinstance(data['data']['age'], int), "字段 age 应该是整数类型"
        assert isinstance(data['data']['status'], str), "字段 status 应该是字符串类型"
        assert len(data['data']['status']) > 0, "字段 status 不应为空字符串"
        assert data['data']['status'] in ["active", "inactive"], "字段 status 值不在允许值范围内"
        assert isinstance(data['data']['created_at'], str), "字段 created_at 应该是字符串类型"
        assert len(data['data']['created_at']) > 0, "字段 created_at 不应为空字符串"
        assert isinstance(data['data']['updated_at'], str), "字段 updated_at 应该是字符串类型"
        assert len(data['data']['updated_at']) > 0, "字段 updated_at 不应为空字符串"

    def test_post_users_error_400(self, api_client):
        """请求参数错误"""
        url = f"http://localhost:8080/api/v1/users"

        # 发送无效参数
        resp = api_client.post(url, json={"invalid": "data"})

        # 断言错误状态码
        assert resp.status_code == 400, \
            f"期望状态码 400, 实际 {resp.status_code}"

        # 断言错误响应结构
        data = resp.json()
        # 断言必填字段 'code' 存在
        assert "code" in data, "响应缺少必填字段: code"
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        # 断言必填字段 'message' 存在
        assert "message" in data, "响应缺少必填字段: message"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['details'], str), "字段 details 应该是字符串类型"
        assert len(data['details']) > 0, "字段 details 不应为空字符串"

    def test_post_users_error_409(self, api_client):
        """用户名已存在"""
        url = f"http://localhost:8080/api/v1/users"

        resp = api_client.post(url, json={})

        # 断言错误状态码
        assert resp.status_code == 409, \
            f"期望状态码 409, 实际 {resp.status_code}"

        # 断言错误响应结构
        data = resp.json()
        # 断言必填字段 'code' 存在
        assert "code" in data, "响应缺少必填字段: code"
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        # 断言必填字段 'message' 存在
        assert "message" in data, "响应缺少必填字段: message"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['details'], str), "字段 details 应该是字符串类型"
        assert len(data['details']) > 0, "字段 details 不应为空字符串"



class TestUsersByUseridGet:
    """根据ID获取用户详情 (GET /users/{userId})"""

    def test_get_users_by_id_success(self, api_client, created_user, sample_user_data):
        url = f"http://localhost:8080/api/v1/users/{created_user.get("id", 1)}"

        # 发送请求
        resp = api_client.get(url)

        # 断言 HTTP 状态码
        assert resp.status_code == 200, \
            f"期望状态码 200, 实际 {resp.status_code}: {resp.text}"

        # 断言响应头 Content-Type
        assert "application/json" in resp.headers.get("Content-Type", ""), \
            "响应 Content-Type 不是 application/json"

        # 断言响应体 JSON 结构
        data = resp.json()
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['data'], dict), "字段 data 应该是对象类型"
        # 断言必填字段 'id' 存在
        assert "id" in data['data'], "响应缺少必填字段: id"
        assert isinstance(data['data']['id'], int), "字段 id 应该是整数类型"
        # 断言必填字段 'username' 存在
        assert "username" in data['data'], "响应缺少必填字段: username"
        assert isinstance(data['data']['username'], str), "字段 username 应该是字符串类型"
        assert len(data['data']['username']) > 0, "字段 username 不应为空字符串"
        # 断言必填字段 'email' 存在
        assert "email" in data['data'], "响应缺少必填字段: email"
        assert isinstance(data['data']['email'], str), "字段 email 应该是字符串类型"
        assert len(data['data']['email']) > 0, "字段 email 不应为空字符串"
        assert isinstance(data['data']['age'], int), "字段 age 应该是整数类型"
        assert isinstance(data['data']['status'], str), "字段 status 应该是字符串类型"
        assert len(data['data']['status']) > 0, "字段 status 不应为空字符串"
        assert data['data']['status'] in ["active", "inactive"], "字段 status 值不在允许值范围内"
        assert isinstance(data['data']['created_at'], str), "字段 created_at 应该是字符串类型"
        assert len(data['data']['created_at']) > 0, "字段 created_at 不应为空字符串"
        assert isinstance(data['data']['updated_at'], str), "字段 updated_at 应该是字符串类型"
        assert len(data['data']['updated_at']) > 0, "字段 updated_at 不应为空字符串"

    def test_get_users_by_id_error_404(self, api_client):
        """用户不存在"""
        url = f"http://localhost:8080/api/v1/users/{created_user.get("id", 1)}"

        # 使用不存在的资源
        url = "http://localhost:8080/api/v1/users/99999999"
        resp = api_client.get(url)

        # 断言错误状态码
        assert resp.status_code == 404, \
            f"期望状态码 404, 实际 {resp.status_code}"

        # 断言错误响应结构
        data = resp.json()
        # 断言必填字段 'code' 存在
        assert "code" in data, "响应缺少必填字段: code"
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        # 断言必填字段 'message' 存在
        assert "message" in data, "响应缺少必填字段: message"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['details'], str), "字段 details 应该是字符串类型"
        assert len(data['details']) > 0, "字段 details 不应为空字符串"



class TestUsersByUseridPut:
    """更新用户信息 (PUT /users/{userId})"""

    def test_put_users_by_id_success(self, api_client, created_user, sample_user_data):
        url = f"http://localhost:8080/api/v1/users/{created_user.get("id", 1)}"
        payload = {
            "email": 'newemail@example.com',
            "age": 30,
            "status": 'active',
        }

        # 发送请求
        resp = api_client.put(url, json=payload)

        # 断言 HTTP 状态码
        assert resp.status_code == 200, \
            f"期望状态码 200, 实际 {resp.status_code}: {resp.text}"

        # 断言响应头 Content-Type
        assert "application/json" in resp.headers.get("Content-Type", ""), \
            "响应 Content-Type 不是 application/json"

        # 断言响应体 JSON 结构
        data = resp.json()
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['data'], dict), "字段 data 应该是对象类型"
        # 断言必填字段 'id' 存在
        assert "id" in data['data'], "响应缺少必填字段: id"
        assert isinstance(data['data']['id'], int), "字段 id 应该是整数类型"
        # 断言必填字段 'username' 存在
        assert "username" in data['data'], "响应缺少必填字段: username"
        assert isinstance(data['data']['username'], str), "字段 username 应该是字符串类型"
        assert len(data['data']['username']) > 0, "字段 username 不应为空字符串"
        # 断言必填字段 'email' 存在
        assert "email" in data['data'], "响应缺少必填字段: email"
        assert isinstance(data['data']['email'], str), "字段 email 应该是字符串类型"
        assert len(data['data']['email']) > 0, "字段 email 不应为空字符串"
        assert isinstance(data['data']['age'], int), "字段 age 应该是整数类型"
        assert isinstance(data['data']['status'], str), "字段 status 应该是字符串类型"
        assert len(data['data']['status']) > 0, "字段 status 不应为空字符串"
        assert data['data']['status'] in ["active", "inactive"], "字段 status 值不在允许值范围内"
        assert isinstance(data['data']['created_at'], str), "字段 created_at 应该是字符串类型"
        assert len(data['data']['created_at']) > 0, "字段 created_at 不应为空字符串"
        assert isinstance(data['data']['updated_at'], str), "字段 updated_at 应该是字符串类型"
        assert len(data['data']['updated_at']) > 0, "字段 updated_at 不应为空字符串"

    def test_put_users_by_id_error_404(self, api_client):
        """用户不存在"""
        url = f"http://localhost:8080/api/v1/users/{created_user.get("id", 1)}"

        # 使用不存在的资源
        url = "http://localhost:8080/api/v1/users/99999999"
        resp = api_client.put(url, json={})

        # 断言错误状态码
        assert resp.status_code == 404, \
            f"期望状态码 404, 实际 {resp.status_code}"

        # 断言错误响应结构
        data = resp.json()
        # 断言必填字段 'code' 存在
        assert "code" in data, "响应缺少必填字段: code"
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        # 断言必填字段 'message' 存在
        assert "message" in data, "响应缺少必填字段: message"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['details'], str), "字段 details 应该是字符串类型"
        assert len(data['details']) > 0, "字段 details 不应为空字符串"



class TestUsersByUseridDelete:
    """删除用户 (DELETE /users/{userId})"""

    def test_delete_users_by_id_success(self, api_client, created_user, sample_user_data):
        url = f"http://localhost:8080/api/v1/users/{created_user.get("id", 1)}"

        # 发送请求
        resp = api_client.delete(url)

        # 断言 HTTP 状态码
        assert resp.status_code == 204, \
            f"期望状态码 204, 实际 {resp.status_code}: {resp.text}"

        # 204 No Content 断言无响应体
        assert len(resp.content) == 0, '204 响应不应包含内容'

    def test_delete_users_by_id_error_404(self, api_client):
        """用户不存在"""
        url = f"http://localhost:8080/api/v1/users/{created_user.get("id", 1)}"

        # 使用不存在的资源
        url = "http://localhost:8080/api/v1/users/99999999"
        resp = api_client.delete(url)

        # 断言错误状态码
        assert resp.status_code == 404, \
            f"期望状态码 404, 实际 {resp.status_code}"

        # 断言错误响应结构
        data = resp.json()
        # 断言必填字段 'code' 存在
        assert "code" in data, "响应缺少必填字段: code"
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        # 断言必填字段 'message' 存在
        assert "message" in data, "响应缺少必填字段: message"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['details'], str), "字段 details 应该是字符串类型"
        assert len(data['details']) > 0, "字段 details 不应为空字符串"



class TestAuthLoginPost:
    """用户登录 (POST /auth/login)"""

    def test_post_auth_login_success(self, api_client, created_user, sample_user_data):
        url = f"http://localhost:8080/api/v1/auth/login"
        payload = {
            "username": 'zhangsan',
            "password": 'password123',
        }

        # 发送请求
        resp = api_client.post(url, json=payload)

        # 断言 HTTP 状态码
        assert resp.status_code == 200, \
            f"期望状态码 200, 实际 {resp.status_code}: {resp.text}"

        # 断言响应头 Content-Type
        assert "application/json" in resp.headers.get("Content-Type", ""), \
            "响应 Content-Type 不是 application/json"

        # 断言响应体 JSON 结构
        data = resp.json()
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['data'], dict), "字段 data 应该是对象类型"
        assert isinstance(data['data']['token'], str), "字段 token 应该是字符串类型"
        assert len(data['data']['token']) > 0, "字段 token 不应为空字符串"
        assert isinstance(data['data']['expires_in'], int), "字段 expires_in 应该是整数类型"
        assert isinstance(data['data']['user_info'], dict), "字段 user_info 应该是对象类型"
        # 断言必填字段 'id' 存在
        assert "id" in data['data']['user_info'], "响应缺少必填字段: id"
        assert isinstance(data['data']['user_info']['id'], int), "字段 id 应该是整数类型"
        # 断言必填字段 'username' 存在
        assert "username" in data['data']['user_info'], "响应缺少必填字段: username"
        assert isinstance(data['data']['user_info']['username'], str), "字段 username 应该是字符串类型"
        assert len(data['data']['user_info']['username']) > 0, "字段 username 不应为空字符串"
        # 断言必填字段 'email' 存在
        assert "email" in data['data']['user_info'], "响应缺少必填字段: email"
        assert isinstance(data['data']['user_info']['email'], str), "字段 email 应该是字符串类型"
        assert len(data['data']['user_info']['email']) > 0, "字段 email 不应为空字符串"
        assert isinstance(data['data']['user_info']['age'], int), "字段 age 应该是整数类型"
        assert isinstance(data['data']['user_info']['status'], str), "字段 status 应该是字符串类型"
        assert len(data['data']['user_info']['status']) > 0, "字段 status 不应为空字符串"
        assert data['data']['user_info']['status'] in ["active", "inactive"], "字段 status 值不在允许值范围内"
        assert isinstance(data['data']['user_info']['created_at'], str), "字段 created_at 应该是字符串类型"
        assert len(data['data']['user_info']['created_at']) > 0, "字段 created_at 不应为空字符串"
        assert isinstance(data['data']['user_info']['updated_at'], str), "字段 updated_at 应该是字符串类型"
        assert len(data['data']['user_info']['updated_at']) > 0, "字段 updated_at 不应为空字符串"

    def test_post_auth_login_error_401(self, api_client):
        """用户名或密码错误"""
        url = f"http://localhost:8080/api/v1/auth/login"

        # 使用错误的认证信息
        resp = api_client.post(url, json={})

        # 断言错误状态码
        assert resp.status_code == 401, \
            f"期望状态码 401, 实际 {resp.status_code}"

        # 断言错误响应结构
        data = resp.json()
        # 断言必填字段 'code' 存在
        assert "code" in data, "响应缺少必填字段: code"
        assert isinstance(data['code'], int), "字段 code 应该是整数类型"
        # 断言必填字段 'message' 存在
        assert "message" in data, "响应缺少必填字段: message"
        assert isinstance(data['message'], str), "字段 message 应该是字符串类型"
        assert len(data['message']) > 0, "字段 message 不应为空字符串"
        assert isinstance(data['details'], str), "字段 details 应该是字符串类型"
        assert len(data['details']) > 0, "字段 details 不应为空字符串"


