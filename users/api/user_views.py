import math, base64,  openai, environ, json
from django.db import DatabaseError
from django.core.files.base import ContentFile
from django.core.exceptions import ObjectDoesNotExist
from django.forms import EmailField
from django.contrib.auth import authenticate, login
from django.middleware import csrf
from rest_framework.views import APIView
from rest_framework.parsers import FileUploadParser, MultiPartParser, FormParser
from rest_framework import (
    exceptions as rest_exceptions,
    
    decorators as rest_decorators,
    permissions as rest_permissions,
    status as rest_status,
)
from rest_framework.response import Response
from rest_framework_simplejwt import (
    tokens,
    views as jwt_views,
    serializers as jwt_serializers,
    exceptions as jwt_exceptions,
)
from drf_yasg.utils import swagger_auto_schema
from django.conf import settings
from asgiref.sync import sync_to_async
from users import models

# from app.helpers.async_user_helpers import *
from users.helpers.sync_user_helpers import *
from users.serializers import user_serializers, user_account_file_serializers

# Create your views here.
env = environ.Env()
environ.Env.read_env()


def get_user_tokens(user):
    refresh = tokens.RefreshToken.for_user(user)
    return {"refresh_token": str(refresh), "access_token": str(refresh.access_token)}


def auth_response(request, user):
    """Issue JWT cookies + tokens for a signed-in user (shared by password and Google sign-in)."""
    tokens = get_user_tokens(user)
    res = Response()
    res.set_cookie(
        key=settings.SIMPLE_JWT["AUTH_COOKIE"],
        value=tokens["access_token"],
        expires=settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"],
        httponly=settings.SIMPLE_JWT["AUTH_COOKIE_HTTP_ONLY"],
        samesite='None',
        secure=True
    )
    res.set_cookie(
        key=settings.SIMPLE_JWT["AUTH_COOKIE_REFRESH"],
        value=tokens["refresh_token"],
        expires=settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"],
        secure=settings.SIMPLE_JWT["AUTH_COOKIE_SECURE"],
        httponly=settings.SIMPLE_JWT["AUTH_COOKIE_HTTP_ONLY"],
        samesite=settings.SIMPLE_JWT["AUTH_COOKIE_SAMESITE"],
    )
    res.data = tokens
    res["X-CSRFToken"] = csrf.get_token(request)
    return res


@rest_decorators.api_view(["GET"])
@rest_decorators.permission_classes([])
@rest_decorators.authentication_classes([])
def googleConfigView(request):
    """Public: tells the frontend which Google OAuth client ID to use (empty = Google sign-in off)."""
    return Response({"client_id": env("GOOGLE_CLIENT_ID", default="")})


@rest_decorators.api_view(["POST"])
@rest_decorators.permission_classes([])
@rest_decorators.authentication_classes([])
def googleLoginView(request):
    """Sign in or sign up with a Google ID token (credential from Google Identity Services)."""
    from google.oauth2 import id_token as google_id_token
    from google.auth.transport import requests as google_requests

    client_id = env("GOOGLE_CLIENT_ID", default="")
    if not client_id:
        raise rest_exceptions.APIException("Google sign-in is not configured.")
    credential = request.data.get("credential")
    if not credential:
        raise rest_exceptions.ValidationError({"credential": "This field is required."})
    try:
        info = google_id_token.verify_oauth2_token(credential, google_requests.Request(), client_id)
    except ValueError:
        raise rest_exceptions.AuthenticationFailed("Invalid Google token.")
    if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise rest_exceptions.AuthenticationFailed("Invalid Google token issuer.")
    email = (info.get("email") or "").strip().lower()
    if not email or not info.get("email_verified"):
        raise rest_exceptions.AuthenticationFailed("Google account email is not verified.")

    user = models.UserAccount.objects.filter(email__iexact=email).first()
    created = False
    if user is None:
        user = models.UserAccount.objects.create_user(
            email=email,
            password=None,  # unusable password: this account signs in with Google
            first_name=info.get("given_name") or (info.get("name") or "").split(" ")[0] or "",
            last_name=info.get("family_name") or "",
        )
        created = True
    if not user.is_active:
        raise rest_exceptions.AuthenticationFailed("This account is disabled.")

    res = auth_response(request, user)
    res.data["created"] = created
    return res


@swagger_auto_schema(method="POST", request_body=user_serializers.LoginSerializer)
@rest_decorators.api_view(["POST"])
@rest_decorators.permission_classes([])
def loginView(request):
    serializer = user_serializers.LoginSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    email = serializer.validated_data["email"]
    password = serializer.validated_data["password"]
    user = authenticate(email=email, password=password)
    if user is not None:
        return auth_response(request, user)
    raise rest_exceptions.AuthenticationFailed("Username or Password is incorrect!")


@swagger_auto_schema(
    method="POST", request_body=user_serializers.RegistrationSerializer
)
@rest_decorators.api_view(["POST"])
@rest_decorators.permission_classes([])
def registerView(request):
    serializer = user_serializers.RegistrationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    user = serializer.save()

    if user is not None:
        return Response("Registered!")
    # return response.Response("Registered!")
    return rest_exceptions.AuthenticationFailed("Invalid credentials!")


@rest_decorators.api_view(["POST"])
@rest_decorators.permission_classes([rest_permissions.IsAuthenticated])
def logoutView(request):
    try:
        refreshToken = request.COOKIES.get(settings.SIMPLE_JWT["AUTH_COOKIE_REFRESH"])
        token = tokens.RefreshToken(refreshToken)
        token.blacklist()

        res = Response()
        res.delete_cookie(settings.SIMPLE_JWT["AUTH_COOKIE"])
        res.delete_cookie(settings.SIMPLE_JWT["AUTH_COOKIE_REFRESH"])
        res.delete_cookie("X-CSRFToken")
        res.delete_cookie("csrftoken")
        res["X-CSRFToken"] = None

        return res
    except:
        raise rest_exceptions.ParseError("Invalid token")


class CookieTokenRefreshSerializer(jwt_serializers.TokenRefreshSerializer):
    refresh = None

    def validate(self, attrs):
        attrs["refresh"] = self.context["request"].COOKIES.get("refresh")
        if attrs["refresh"]:
            return super().validate(attrs)
        else:
            raise jwt_exceptions.InvalidToken(
                "No valid token found in cookie 'refresh'"
            )


class CookieTokenRefreshView(jwt_views.TokenRefreshView):
    serializer_class = CookieTokenRefreshSerializer

    def finalize_response(self, request, response, *args, **kwargs):
        if response.data.get("refresh"):
            
            response.set_cookie(
                key=settings.SIMPLE_JWT["AUTH_COOKIE_REFRESH"],
                value=response.data["refresh"],
                expires=settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"],
                secure=settings.SIMPLE_JWT["AUTH_COOKIE_SECURE"],
                httponly=settings.SIMPLE_JWT["AUTH_COOKIE_HTTP_ONLY"],
                samesite=settings.SIMPLE_JWT["AUTH_COOKIE_SAMESITE"],
            )

            del response.data["refresh"]
        response["X-CSRFToken"] = request.COOKIES.get("csrftoken")

        return super().finalize_response(request, response, *args, **kwargs)


@rest_decorators.api_view(["GET"])
@rest_decorators.permission_classes([rest_permissions.IsAuthenticated])
def user(request):
    try:
        user = models.UserAccount.objects.get(id=request.user.id)
    except models.UserAccount.DoesNotExist:
        return Response(status_code=404)

    serializer = user_serializers.UserAccountSerializer(user)
    return Response(serializer.data)


class UserInfoPost(APIView):
    @swagger_auto_schema(
        request_body=user_serializers.ReportSerializer, #TODO: create report serializer and use it
        operation_description="POST user_info email",
    )
    def post(self, request):
        serializer = user_serializers.UserInfoSerializer(request.data)
        email = serializer.data.get("email")
        user_info = serializer.data.get("user_info")

        try:
            user = UserAccount.objects.get(email=email)
        except UserAccount.DoesNotExist:
            return Response(status=rest_status.HTTP_404_NOT_FOUND)
        except DatabaseError as db_error:
            return Response(status=rest_status.HTTP_500_INTERNAL_SERVER_ERROR)

        # formatted_user_info = json.dumps(user_info)
        user.user_info = user_info
        user.save()

        return Response(status=rest_status.HTTP_200_OK)


class UserFilesAPIView(APIView):
    
    def post(self, request, *args, **kwargs):
        try:
            user = UserAccount.objects.get(email='admin@mail.ru')
        except UserAccount.DoesNotExist:
            return Response({'message': 'User not found'})
        req_data = request.data

        for item in req_data:
            category = item['category']
            file_data_base64 = item['file']
            
            existing_file = models.UserVerificationFile.objects.filter(user=user, category=category)
            if existing_file.exists():
                continue
            
            # file_data = base64.b64decode(file_data_base64)
            format, imgstr = file_data_base64.split(';base64,') 
            ext = format.split('/')[-1] 
            file = ContentFile(base64.b64decode(imgstr), name='temp.' + ext)
            data = {'user':user.id, 'category':category, 'file':file}
            
            serializer = user_serializers.UserVerificationFileUploadSerializer(data=data)
            if serializer.is_valid():
                serializer.save()
            else:
                return Response({"errors":serializer.errors}, status=rest_status.HTTP_400_BAD_REQUEST)
        
        return Response({'message': 'Files uploaded successfully'}, status=rest_status.HTTP_201_CREATED)


class UserAccountFilesAPIView(APIView):
    permission_classes = [rest_permissions.IsAuthenticated]
    def get(self, request):
        user_account_data = models.UserAccountFilePage.objects.filter(user = request.user)
        
        serializer = user_account_file_serializers.UserAccountFilePageSerializer(user_account_data, many=True)
        if serializer.data == []:
            return Response(False, status=rest_status.HTTP_202_ACCEPTED)
        return Response(serializer.data, status=rest_status.HTTP_200_OK)
    
class UserProfilePhotoUploadAPIView(APIView):
    parser_classes = (MultiPartParser, FormParser)
    def post(self, request):
        user = request.user
        serializer = user_serializers.UserProfileSerializer(user, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=rest_status.HTTP_201_CREATED)
        return Response(serializer.errors, status=rest_status.HTTP_400_BAD_REQUEST)
    def delete(self, request):
        user = request.user

        if user.profile_photo:
            # Delete the user's profile photo
            user.profile_photo.delete()
            user.profile_photo = None  # Remove the reference to the deleted file
            user.save()
            return Response({'message': 'Profile photo deleted successfully.'}, status=rest_status.HTTP_204_NO_CONTENT)
        else:
            return Response({'message': 'No profile photo to delete.'}, status=rest_status.HTTP_404_NOT_FOUND)
        
        

