package com.lifeos.interstitial

import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.StartOffset
import androidx.compose.animation.core.StartOffsetType
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.max
import kotlin.math.min
import kotlinx.coroutines.delay

class InterstitialActivity : ComponentActivity() {
    private val activeIndex = mutableIntStateOf(0)
    private lateinit var store: LifeOsStore
    private lateinit var payload: InterstitialPayload

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = LifeOsStore(this)
        payload = store.loadPayload()
        activeIndex.intValue = resolveIndex(intent)

        setContent {
            InterstitialScreen(
                payload = payload,
                initialIndex = activeIndex.intValue,
                onNextTip = { store.pickNextMessageIndex(payload.messages) },
                onDismiss = { finishAndRemoveTask() }
            )
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (::store.isInitialized && ::payload.isInitialized) {
            activeIndex.intValue = resolveIndex(intent)
        }
    }

    private fun resolveIndex(targetIntent: Intent?): Int {
        val raw = targetIntent?.getIntExtra(EXTRA_INDEX, -1) ?: -1
        return if (raw in payload.messages.indices) raw else store.pickNextMessageIndex(payload.messages)
    }

    companion object {
        const val EXTRA_INDEX = "extra_index"
    }
}

@Composable
fun InterstitialScreen(
    payload: InterstitialPayload,
    initialIndex: Int,
    onNextTip: () -> Int,
    onDismiss: () -> Unit
) {
    val colors = rememberLifeOsColors(payload)
    val messages = payload.messages
    var index by remember(initialIndex) {
        mutableIntStateOf(initialIndex.coerceIn(0, (messages.size - 1).coerceAtLeast(0)))
    }
    val msg = messages[index]
    val cardAccent = colors.accentFor(msg.color)

    var progress by remember(index) { mutableFloatStateOf(0f) }
    val animatedProgress by animateFloatAsState(targetValue = progress, label = "loadingProgress")

    LaunchedEffect(index, payload.durationSeconds) {
        val totalMs = payload.durationSeconds.coerceIn(3, 60) * 1000L
        val stepMs = 100L
        var elapsed = 0L
        progress = 0f
        while (elapsed < totalMs) {
            delay(stepMs)
            elapsed += stepMs
            progress = (elapsed.toFloat() / totalMs.toFloat()).coerceIn(0f, 1f)
        }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(colors.bg)
    ) {
        BreathingBackground(
            accentColor = cardAccent,
            modifier = Modifier.fillMaxSize()
        )

        Box(
            modifier = Modifier
                .fillMaxSize()
                .safeDrawingPadding()
                .padding(horizontal = 20.dp, vertical = 20.dp)
        ) {
        // Top Brand Strip
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .align(Alignment.TopCenter),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .clip(CircleShape)
                        .background(cardAccent)
                )
                Text(
                    text = "${payload.householdName.uppercase()} • LOADING TIP",
                    color = colors.textMuted,
                    fontSize = 11.sp,
                    fontFamily = FontFamily.Monospace,
                    letterSpacing = 1.sp
                )
            }
            Text(
                text = "${index + 1} / ${messages.size}",
                color = colors.textMuted,
                fontSize = 11.sp,
                fontFamily = FontFamily.Monospace
            )
        }

        // Center Loading Card
        Surface(
            modifier = Modifier
                .fillMaxWidth()
                .align(Alignment.Center),
            shape = RoundedCornerShape(16.dp),
            color = colors.surface,
            border = BorderStroke(1.dp, colors.border),
            shadowElevation = 10.dp
        ) {
            Column(modifier = Modifier.fillMaxWidth()) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(3.dp)
                        .background(cardAccent)
                )
                Column(
                    modifier = Modifier.padding(24.dp),
                    verticalArrangement = Arrangement.spacedBy(14.dp)
                ) {
                    Surface(
                        shape = RoundedCornerShape(999.dp),
                        color = cardAccent.copy(alpha = 0.15f)
                    ) {
                        Text(
                            text = msg.category.uppercase(),
                            color = cardAccent,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Bold,
                            fontFamily = FontFamily.Monospace,
                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp)
                        )
                    }

                    Text(
                        text = msg.title,
                        color = colors.text,
                        fontSize = 24.sp,
                        fontWeight = FontWeight.Bold,
                        lineHeight = 30.sp
                    )

                    if (msg.body.isNotBlank()) {
                        Text(
                            text = msg.body,
                            color = colors.textMuted,
                            fontSize = 15.sp,
                            lineHeight = 22.sp
                        )
                    }

                    if (payload.currentContext.isNotBlank()) {
                        Surface(
                            shape = RoundedCornerShape(10.dp),
                            color = colors.surface2,
                            border = BorderStroke(1.dp, colors.border)
                        ) {
                            Text(
                                text = "Current Context: ${payload.currentContext}",
                                color = colors.textMuted,
                                fontSize = 12.sp,
                                lineHeight = 17.sp,
                                modifier = Modifier.padding(10.dp)
                            )
                        }
                    }

                    Spacer(modifier = Modifier.height(4.dp))

                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Text(
                                text = if (progress >= 1f) "READY TO CONTINUE" else "PAUSING TO RECENTER",
                                color = colors.textMuted,
                                fontSize = 11.sp,
                                fontFamily = FontFamily.Monospace
                            )
                            Text(
                                text = "${(progress * 100).toInt()}%",
                                color = colors.textMuted,
                                fontSize = 11.sp,
                                fontFamily = FontFamily.Monospace
                            )
                        }
                        LinearProgressIndicator(
                            progress = { animatedProgress },
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(6.dp)
                                .clip(RoundedCornerShape(999.dp)),
                            color = cardAccent,
                            trackColor = colors.surface2
                        )
                    }

                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(top = 6.dp),
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        OutlinedButton(
                            onClick = { index = onNextTip() },
                            modifier = Modifier.weight(1f),
                            border = BorderStroke(1.dp, colors.border),
                            colors = ButtonDefaults.outlinedButtonColors(contentColor = colors.text)
                        ) {
                            Text("Next Tip")
                        }
                        Button(
                            onClick = onDismiss,
                            modifier = Modifier
                                .weight(1f)
                                .semantics { contentDescription = "Touch grass to continue" },
                            border = BorderStroke(1.dp, colors.green.copy(alpha = 0.7f)),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = colors.green.copy(alpha = 0.18f),
                                contentColor = colors.green
                            )
                        ) {
                            GrassTuftIcon(
                                baseGreen = colors.green,
                                modifier = Modifier.size(width = 34.dp, height = 22.dp)
                            )
                        }
                    }
                }
            }
        }
        }
    }
}

@Composable
private fun BreathingBackground(
    accentColor: Color,
    modifier: Modifier = Modifier
) {
    val context = LocalContext.current
    val reduceMotion = remember(context) {
        runCatching {
            Settings.Global.getFloat(
                context.contentResolver,
                Settings.Global.ANIMATOR_DURATION_SCALE,
                1f
            ) == 0f
        }.getOrDefault(false)
    }

    val animatedAccent by animateColorAsState(
        targetValue = accentColor,
        animationSpec = tween(durationMillis = 450),
        label = "breathAccent"
    )

    val breathPhase: Float
    val outerPhase: Float
    if (reduceMotion) {
        breathPhase = 0.5f
        outerPhase = 0.5f
    } else {
        val infiniteTransition = rememberInfiniteTransition(label = "breathingBg")
        val primary by infiniteTransition.animateFloat(
            initialValue = 0f,
            targetValue = 1f,
            animationSpec = infiniteRepeatable(
                animation = tween(durationMillis = 3800, easing = FastOutSlowInEasing),
                repeatMode = RepeatMode.Reverse
            ),
            label = "breathPrimary"
        )
        val outer by infiniteTransition.animateFloat(
            initialValue = 0f,
            targetValue = 1f,
            animationSpec = infiniteRepeatable(
                animation = tween(durationMillis = 3800, easing = FastOutSlowInEasing),
                repeatMode = RepeatMode.Reverse,
                initialStartOffset = StartOffset(550, StartOffsetType.FastForward)
            ),
            label = "breathOuter"
        )
        breathPhase = primary
        outerPhase = outer
    }

    Canvas(modifier = modifier) {
        val minDim = min(size.width, size.height)
        val maxDim = max(size.width, size.height)
        if (minDim <= 0f || maxDim <= 0f) return@Canvas
        val center = Offset(size.width * 0.5f, size.height * 0.5f)
        val auraCenter = Offset(size.width * 0.5f, size.height * 0.46f)
        val innerStrokePx = 1.75.dp.toPx()
        val outerStrokePx = 1.25.dp.toPx()

        // 0. Subtle full-screen ambient color wash so the entire backdrop visibly breathes
        val washAlpha = 0.04f + 0.14f * breathPhase
        drawRect(
            brush = Brush.verticalGradient(
                0.0f to animatedAccent.copy(alpha = washAlpha * 0.85f),
                0.5f to animatedAccent.copy(alpha = washAlpha),
                1.0f to animatedAccent.copy(alpha = washAlpha * 0.65f)
            )
        )

        // 1. Primary vivid breathing aura
        val auraScale = 0.78f + 0.42f * breathPhase
        val auraAlpha = 0.14f + 0.30f * breathPhase
        val auraRadius = (maxDim * 0.62f) * auraScale
        drawCircle(
            brush = Brush.radialGradient(
                0.0f to animatedAccent.copy(alpha = auraAlpha),
                0.48f to animatedAccent.copy(alpha = auraAlpha * 0.52f),
                0.78f to animatedAccent.copy(alpha = auraAlpha * 0.16f),
                1.0f to Color.Transparent,
                center = auraCenter,
                radius = auraRadius
            ),
            radius = auraRadius,
            center = auraCenter
        )

        // 2. Inner concentric breathing ring
        val innerScale = 0.76f + 0.42f * breathPhase
        val innerRadius = (minDim * 0.40f) * innerScale
        val innerFillAlpha = 0.04f + 0.14f * breathPhase
        val innerStrokeAlpha = 0.12f + 0.36f * breathPhase
        drawCircle(
            brush = Brush.radialGradient(
                0.48f to Color.Transparent,
                1.0f to animatedAccent.copy(alpha = innerFillAlpha),
                center = center,
                radius = innerRadius
            ),
            radius = innerRadius,
            center = center
        )
        drawCircle(
            color = animatedAccent.copy(alpha = innerStrokeAlpha),
            radius = innerRadius,
            center = center,
            style = Stroke(width = innerStrokePx)
        )

        // 3. Outer concentric breathing ring (subtle phase offset)
        val outerScale = 0.82f + 0.40f * outerPhase
        val outerRadius = (minDim * 0.54f) * outerScale
        val outerStrokeAlpha = 0.07f + 0.24f * outerPhase
        drawCircle(
            color = animatedAccent.copy(alpha = outerStrokeAlpha),
            radius = outerRadius,
            center = center,
            style = Stroke(width = outerStrokePx)
        )
    }
}

@Composable
private fun GrassTuftIcon(
    baseGreen: Color,
    modifier: Modifier = Modifier
) {
    val deepGreen = Color(0xFF238636)
    val brightGreen = Color(0xFF56D364)
    val highlightGreen = Color(0xFF7EE787)
    val turfBase = Color(0xFF2EA043)

    Canvas(modifier = modifier) {
        val sx = size.width / 36f
        val sy = size.height / 24f

        fun blade(
            startX: Float,
            startY: Float,
            c1x: Float,
            c1y: Float,
            c2x: Float,
            c2y: Float,
            tipX: Float,
            tipY: Float,
            c3x: Float,
            c3y: Float,
            c4x: Float,
            c4y: Float,
            endX: Float,
            endY: Float,
            color: Color
        ) {
            val path = Path().apply {
                moveTo(startX * sx, startY * sy)
                cubicTo(c1x * sx, c1y * sy, c2x * sx, c2y * sy, tipX * sx, tipY * sy)
                cubicTo(c3x * sx, c3y * sy, c4x * sx, c4y * sy, endX * sx, endY * sy)
                close()
            }
            drawPath(path = path, color = color)
        }

        // Outer blades
        blade(9.5f, 21f, 7f, 17f, 5f, 14f, 3.2f, 11.2f, 6.4f, 13f, 9.5f, 16.5f, 12.2f, 21f, deepGreen)
        blade(26.5f, 21f, 29f, 17f, 31f, 14f, 32.8f, 11.2f, 29.6f, 13f, 26.5f, 16.5f, 23.8f, 21f, deepGreen)

        // Mid blades
        blade(12.2f, 21f, 11f, 14.5f, 10.2f, 9.5f, 9.2f, 4.5f, 12.4f, 9f, 14.5f, 14.5f, 16f, 21f, baseGreen)
        blade(23.8f, 21f, 25f, 14.5f, 25.8f, 9.5f, 26.8f, 5f, 23.6f, 9.5f, 21.5f, 14.5f, 20f, 21f, baseGreen)

        // Tall center blade
        blade(15.8f, 21f, 16.3f, 13.5f, 17.2f, 7.5f, 18.6f, 2.2f, 19.8f, 8f, 20.3f, 14f, 20.2f, 21f, brightGreen)

        // Foreground sprouts
        blade(14.2f, 21f, 13.8f, 16.8f, 13.5f, 13.8f, 13.2f, 11f, 15f, 14f, 16.2f, 17.2f, 16.8f, 21f, highlightGreen)
        blade(21.8f, 21f, 22.3f, 17f, 22.8f, 14.2f, 23.4f, 11.6f, 21.5f, 14.4f, 20.3f, 17.4f, 19.6f, 21f, highlightGreen)

        // Subtle turf mound base
        val basePath = Path().apply {
            moveTo(5f * sx, 21.6f * sy)
            cubicTo(13f * sx, 19.4f * sy, 23f * sx, 19.4f * sy, 31f * sx, 21.6f * sy)
            cubicTo(23f * sx, 22.6f * sy, 13f * sx, 22.6f * sy, 5f * sx, 21.6f * sy)
            close()
        }
        drawPath(path = basePath, color = turfBase)
    }
}
