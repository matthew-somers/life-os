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
                        if (payload.touchGrassButton) {
                            TouchGrassButton(
                                onClick = onDismiss,
                                modifier = Modifier.weight(1f)
                            )
                        } else {
                            Button(
                                onClick = onDismiss,
                                modifier = Modifier.weight(1f),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = cardAccent,
                                    contentColor = Color.White
                                )
                            ) {
                                Text("Continue")
                            }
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
private fun TouchGrassButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(
        onClick = onClick,
        modifier = modifier
            .height(ButtonDefaults.MinHeight)
            .semantics { contentDescription = "Touch grass to continue" },
        shape = ButtonDefaults.shape,
        color = Color(0xFF237A34),
        border = BorderStroke(1.5.dp, Color(0xFF47B858)),
        shadowElevation = 2.dp
    ) {
        Canvas(modifier = Modifier.fillMaxSize()) {
            val w = size.width
            val h = size.height
            if (w <= 0f || h <= 0f) return@Canvas

            // Sunlit meadow backdrop so individual grass blades stand out crisply
            drawRect(
                brush = Brush.verticalGradient(
                    0.0f to Color(0xFFB7F0A8),
                    0.42f to Color(0xFF6CD174),
                    0.78f to Color(0xFF2C8A3D),
                    1.0f to Color(0xFF174F24)
                )
            )

            fun drawBlade(
                xNorm: Float,
                widthNorm: Float,
                heightNorm: Float,
                leanNorm: Float,
                color: Color
            ) {
                val baseX = xNorm * w
                val halfW = (widthNorm * w) * 0.5f
                val tipX = (xNorm + leanNorm) * w
                val tipY = h * (1f - heightNorm)
                val midY = h * (1f - heightNorm * 0.55f)
                val curveX = (xNorm + leanNorm * 0.35f) * w

                val path = Path().apply {
                    moveTo(baseX - halfW, h)
                    cubicTo(
                        baseX - halfW * 0.6f, midY,
                        curveX - halfW * 0.25f, tipY + (h - tipY) * 0.28f,
                        tipX, tipY
                    )
                    cubicTo(
                        curveX + halfW * 0.25f, tipY + (h - tipY) * 0.32f,
                        baseX + halfW * 0.65f, midY,
                        baseX + halfW, h
                    )
                    close()
                }
                drawPath(path = path, color = color)
            }

            // Back row: taller deep-green lawn blades across the full width
            val backCount = 24
            val backHeights = floatArrayOf(0.82f, 0.68f, 0.88f, 0.74f, 0.85f, 0.64f, 0.79f)
            val backLeans = floatArrayOf(-0.025f, 0.03f, 0.018f, -0.02f, 0.035f, -0.015f, 0.022f)
            for (i in 0 until backCount) {
                val x = (i + 0.5f) / backCount
                drawBlade(
                    xNorm = x,
                    widthNorm = 0.055f,
                    heightNorm = backHeights[i % backHeights.size],
                    leanNorm = backLeans[i % backLeans.size],
                    color = if (i % 2 == 0) Color(0xFF1E6E2F) else Color(0xFF257D37)
                )
            }

            // Middle row: lush vibrant lawn blades
            val midCount = 28
            val midHeights = floatArrayOf(0.62f, 0.76f, 0.54f, 0.71f, 0.58f, 0.74f, 0.65f)
            val midLeans = floatArrayOf(0.028f, -0.022f, 0.016f, 0.032f, -0.026f, 0.02f, -0.014f)
            for (i in 0 until midCount) {
                val x = (i + 0.25f) / midCount
                drawBlade(
                    xNorm = x,
                    widthNorm = 0.048f,
                    heightNorm = midHeights[i % midHeights.size],
                    leanNorm = midLeans[i % midLeans.size],
                    color = if (i % 3 == 0) Color(0xFF33A346) else Color(0xFF3CB850)
                )
            }

            // Front row: shorter sunlit fresh blades
            val frontCount = 22
            val frontHeights = floatArrayOf(0.46f, 0.36f, 0.52f, 0.41f, 0.49f, 0.34f)
            val frontLeans = floatArrayOf(-0.018f, 0.024f, -0.012f, 0.02f, 0.028f, -0.022f)
            for (i in 0 until frontCount) {
                val x = (i + 0.65f) / frontCount
                drawBlade(
                    xNorm = x,
                    widthNorm = 0.042f,
                    heightNorm = frontHeights[i % frontHeights.size],
                    leanNorm = frontLeans[i % frontLeans.size],
                    color = if (i % 2 == 0) Color(0xFF67DC6E) else Color(0xFF83EB7F)
                )
            }

            // Subtle dark turf base along the bottom edge
            drawRect(
                brush = Brush.verticalGradient(
                    0.0f to Color.Transparent,
                    0.78f to Color.Transparent,
                    1.0f to Color(0xFF133D1B).copy(alpha = 0.85f)
                )
            )
        }
    }
}
