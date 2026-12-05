"""
SPDX-FileCopyrightText: 2017 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

from django.contrib.auth import get_user_model
from parler_rest.fields import TranslatedFieldsField
from parler_rest.serializers import TranslatableModelSerializer
from rest_framework import serializers
from rest_framework.fields import DateTimeField, SerializerMethodField

from nextcloudappstore.core.models import (
    App,
    AppApiEnvironmentVariable,
    AppApiReleaseApiScope,
    AppApiReleaseDeployMethod,
    AppAuthor,
    AppRating,
    AppRelease,
    Category,
    DatabaseDependency,
    NextcloudRelease,
    PhpExtensionDependency,
    Screenshot,
    Video,
)
from nextcloudappstore.core.validators import (
    APP_ID_MAX_LENGTH,
    APP_ID_REGEX,
    HttpsUrlValidator,
)


class PhpExtensionDependencySerializer(serializers.ModelSerializer):
    id = serializers.ReadOnlyField(source="php_extension.id")
    version_spec = SerializerMethodField()
    raw_version_spec = SerializerMethodField()

    class Meta:
        model = PhpExtensionDependency
        fields = ("id", "version_spec", "raw_version_spec")

    def get_version_spec(self, obj):
        return obj.version_spec.replace(",", " ")

    def get_raw_version_spec(self, obj):
        return obj.raw_version_spec.replace(",", " ")


class DatabaseDependencySerializer(serializers.ModelSerializer):
    id = serializers.ReadOnlyField(source="database.id")
    version_spec = SerializerMethodField()
    raw_version_spec = SerializerMethodField()

    class Meta:
        model = DatabaseDependency
        fields = ("id", "version_spec", "raw_version_spec")

    def get_version_spec(self, obj):
        return obj.version_spec.replace(",", " ")

    def get_raw_version_spec(self, obj):
        return obj.raw_version_spec.replace(",", " ")


class CategorySerializer(TranslatableModelSerializer):
    translations = TranslatedFieldsField(shared_model=Category)

    class Meta:
        model = Category
        fields = ("id", "translations")


class NextcloudReleaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = NextcloudRelease
        fields = ("has_release", "version", "is_supported")


class AuthorSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppAuthor
        fields = ("name", "mail", "homepage")


class AppReleaseSerializer(serializers.ModelSerializer):
    databases = DatabaseDependencySerializer(many=True, read_only=True, source="databasedependencies")
    php_extensions = PhpExtensionDependencySerializer(many=True, read_only=True, source="phpextensiondependencies")
    php_version_spec = SerializerMethodField()
    platform_version_spec = SerializerMethodField()
    raw_php_version_spec = SerializerMethodField()
    raw_platform_version_spec = SerializerMethodField()
    translations = TranslatedFieldsField(shared_model=AppRelease)

    class Meta:
        model = AppRelease
        fields = (
            "version",
            "php_extensions",
            "databases",
            "shell_commands",
            "php_version_spec",
            "platform_version_spec",
            "min_int_size",
            "download",
            "created",
            "licenses",
            "last_modified",
            "is_nightly",
            "raw_php_version_spec",
            "raw_platform_version_spec",
            "signature",
            "translations",
            "signature_digest",
        )

    def get_platform_version_spec(self, obj):
        return obj.platform_version_spec.replace(",", " ")

    def get_php_version_spec(self, obj):
        return obj.php_version_spec.replace(",", " ")

    def get_raw_platform_version_spec(self, obj):
        return obj.raw_platform_version_spec.replace(",", " ")

    def get_raw_php_version_spec(self, obj):
        return obj.raw_php_version_spec.replace(",", " ")


class DeployMethodSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppApiReleaseDeployMethod
        fields = ("install_type", "install_data")


class ApiScopeSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppApiReleaseApiScope
        fields = ("scope_name",)


class AppApiEnvironmentVariableSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppApiEnvironmentVariable
        fields = ("env_name", "display_name", "description", "default")


class AppApiAppReleaseSerializer(AppReleaseSerializer):
    deploy_methods = DeployMethodSerializer(many=True, read_only=True)
    api_scopes = ApiScopeSerializer(many=True, read_only=True)
    environment_variables = AppApiEnvironmentVariableSerializer(many=True, read_only=True)

    class Meta:
        model = AppRelease
        fields = (
            "version",
            "php_extensions",
            "databases",
            "shell_commands",
            "php_version_spec",
            "platform_version_spec",
            "min_int_size",
            "download",
            "created",
            "licenses",
            "last_modified",
            "is_nightly",
            "raw_php_version_spec",
            "raw_platform_version_spec",
            "signature",
            "translations",
            "signature_digest",
            "aa_is_system",
            "deploy_methods",
            "api_scopes",
            "environment_variables",
        )


class ScreenshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = Screenshot
        fields = ("url", "small_thumbnail")


class VideoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Video
        fields = ("url",)


class AppSerializer(serializers.ModelSerializer):
    releases = AppReleaseSerializer(many=True, read_only=True)
    discussion = SerializerMethodField()
    screenshots = ScreenshotSerializer(many=True, read_only=True)
    videos = VideoSerializer(many=True, read_only=True)
    authors = AuthorSerializer(many=True, read_only=True)
    translations = TranslatedFieldsField(shared_model=App)
    last_modified = DateTimeField(source="last_release")

    class Meta:
        model = App
        fields = (
            "id",
            "categories",
            "user_docs",
            "admin_docs",
            "developer_docs",
            "issue_tracker",
            "website",
            "created",
            "last_modified",
            "releases",
            "screenshots",
            "videos",
            "translations",
            "is_featured",
            "authors",
            "rating_recent",
            "rating_overall",
            "rating_num_recent",
            "rating_num_overall",
            "certificate",
            "discussion",
        )

    def get_discussion(self, obj):
        return obj.discussion_url


class AppApiAppSerializer(AppSerializer):
    releases = AppApiAppReleaseSerializer(many=True, read_only=True)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = get_user_model()
        fields = ("id", "first_name", "last_name")


class AppRatingSerializer(serializers.ModelSerializer):
    user = UserSerializer(many=False, read_only=True)
    translations = TranslatedFieldsField(shared_model=AppRating)

    class Meta:
        model = AppRating
        fields = ("rating", "rated_at", "last_modified", "translations", "user", "app")


class AppReleaseDownloadSerializer(serializers.Serializer):
    download = serializers.URLField(validators=[HttpsUrlValidator()])
    signature = serializers.CharField()
    nightly = serializers.BooleanField(required=False, default=False)


class AppRegisterSerializer(serializers.Serializer):
    certificate = serializers.CharField()
    signature = serializers.CharField()
    is_enterprise_only = serializers.BooleanField(required=False, default=False)


class AppSubmitSerializer(serializers.Serializer):
    app_id = serializers.RegexField(regex=rf"^{APP_ID_REGEX}$", max_length=APP_ID_MAX_LENGTH)
    repository = serializers.URLField()
    csr = serializers.CharField()

    def validate(self, attrs):
        from nextcloudappstore.certificate.validator import (
            CertificateValidator,
            InvalidCertificateException,
        )

        app_id = attrs["app_id"]
        csr = attrs["csr"].strip()
        attrs["csr"] = csr
        try:
            cn = CertificateValidator.get_csr_cn(csr)
        except InvalidCertificateException:
            raise serializers.ValidationError({"csr": "Not a certificate signing request."})
        if cn != app_id:
            raise serializers.ValidationError({"csr": "CSR common name does not match app ID."})
        return attrs
