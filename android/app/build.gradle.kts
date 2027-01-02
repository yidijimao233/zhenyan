import java.time.LocalDateTime
import java.time.ZoneId

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

android {
    namespace = "com.cocvision.demo"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.cocvision.demo"
        minSdk = 24
        targetSdk = 35
        versionCode = 30
        versionName = "2.0 测试版"
        ndk {

            abiFilters += if (project.hasProperty("outside")) listOf("arm64-v8a") else listOf("arm64-v8a", "x86_64")
        }
    }

    buildTypes {

        debug { buildConfigField("long", "EXPIRES", "0L"); buildConfigField("long", "BUILT", "0L") }
        release {
            val day = (project.findProperty("expires") as String?)?.let { LocalDateTime.parse(it).atZone(ZoneId.systemDefault()).toInstant().toEpochMilli() } ?: 0L
            buildConfigField("long", "EXPIRES", "${day}L"); buildConfigField("long", "BUILT", "${System.currentTimeMillis()}L")
            isMinifyEnabled = false

            signingConfig = signingConfigs.getByName("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        viewBinding = true
        buildConfig = true
    }
    androidResources {

        noCompress += "onnx"
    }
}

chaquopy {
    defaultConfig {
        version = "3.12"

        System.getenv("BUILD_PYTHON")?.let { buildPython(it) }
        pip {

            install("numpy==1.26.2")
            install("pillow==11.0.0")
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")

    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.32.0")
}
